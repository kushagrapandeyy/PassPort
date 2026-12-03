// Use the packaged Python implementation so all three interfaces select identical records.
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const crypto = require("node:crypto");
const {spawn, spawnSync} = require("node:child_process");

const root = path.resolve(__dirname, "..");
const windows = process.platform === "win32";
function pythonCommand() {
  const candidates = process.env.PASSPORT_PYTHON
    ? [[process.env.PASSPORT_PYTHON]]
    : windows ? [["py", "-3"], ["python"]] : [["python3"], ["python"]];
  for (const [exe, ...args] of candidates) {
    const result = spawnSync(exe, [...args, "-c",
      "import platform, sys; assert sys.version_info >= (3,11); print(sys.executable, sys.version, platform.machine())"],
      {encoding: "utf8"});
    if (result.status === 0) return {exe, args, identity: result.stdout};
  }
  throw Error("Install Python 3.11+ with venv, or set PASSPORT_PYTHON to its executable.");
}

function cacheKey(identity, moduleName) {
  const hash = crypto.createHash("sha256").update(identity).update(moduleName);
  function add(relative) {
    const absolute = path.join(root, relative);
    if (fs.statSync(absolute).isDirectory()) {
      for (const name of fs.readdirSync(absolute).sort()) {
        if (name !== "__pycache__" && !name.endsWith(".pyc")) add(path.join(relative, name));
      }
    } else {
      hash.update(relative).update("\0").update(fs.readFileSync(absolute));
    }
  }
  for (const part of ["pyproject.toml", "src/passport", "examples/etsy", "bin/runtime.cjs"]) add(part);
  return hash.digest("hex").slice(0, 24);
}

function install(exe, args, cwd) {
  const result = spawnSync(exe, args, {cwd, stdio: ["ignore", 2, 2]});
  if (result.error || result.status !== 0) {
    throw Error("Runtime setup failed. See the Python installer diagnostics above.");
  }
}

function runtime(moduleName) {
  const py = pythonCommand();
  const cache = path.resolve(process.env.PASSPORT_CACHE_DIR ||
    path.join(os.homedir(), ".cache", "passport-research"));
  fs.mkdirSync(cache, {recursive: true, mode: 0o700});
  const pointer = path.join(cache, cacheKey(py.identity, moduleName) + ".ready");
  const interpreter = dir => path.join(dir, windows ? "Scripts/python.exe" : "bin/python");
  if (fs.existsSync(pointer)) {
    const executable = interpreter(path.join(cache, fs.readFileSync(pointer, "utf8")));
    if (fs.existsSync(executable)) return executable;
  }
  // Isolated installs allow concurrent cold starts; publish only a completed environment.
  const dir = fs.mkdtempSync(path.join(cache, "env-"));
  try {
    install(py.exe, [...py.args, "-m", "venv", dir], root);
    const executable = interpreter(dir);
    install(executable, ["-m", "pip", "--disable-pip-version-check", "install", "--prefer-binary",
      moduleName === "passport" ? "." : ".[mcp]"], root);
    const pending = dir + ".ready";
    fs.writeFileSync(pending, path.basename(dir));
    fs.renameSync(pending, pointer);
    return executable;
  } catch (error) {
    fs.rmSync(dir, {recursive: true, force: true});
    throw error;
  }
}

module.exports = function launch(moduleName) {
  try {
    const child = spawn(runtime(moduleName), ["-I", "-m", moduleName, ...process.argv.slice(2)],
      {stdio: "inherit"});
    for (const signal of ["SIGTERM", "SIGINT"]) process.on(signal, () => child.kill(signal));
    child.on("error", error => { console.error(error.message); process.exitCode = 1; });
    child.on("exit", (code, signal) => {
      process.exitCode = code ?? (signal === "SIGINT" ? 130 : 143);
    });
  } catch (error) {
    console.error(error.message);
    process.exitCode = 1;
  }
};
