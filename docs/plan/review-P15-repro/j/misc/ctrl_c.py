"""restore.sh live, then Ctrl-C while the restore runs: SIGINT to the script's whole process
group, as a terminal does. `docker` is bin/docker (records the call; `run` sleeps 20 s)."""
import os, signal, subprocess, sys, time
app = sys.argv[1]
log = os.path.join(app, "calls.log"); open(log, "w").close()
env = dict(os.environ, STUB_LOG=log, STUB_RUN_SLEEP="20", PATH=os.path.join(os.path.dirname(__file__), "bin") + ":" + os.environ["PATH"])
def pre():
    os.setsid(); signal.signal(signal.SIGINT, signal.SIG_DFL)
p = subprocess.Popen(["bash", os.path.join(app, "deploy/restore.sh"), "live", "fah-20261218T040012Z.dump"],
                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env, preexec_fn=pre)
p.stdin.write("restore\n"); p.stdin.flush()
time.sleep(2)
os.killpg(p.pid, signal.SIGINT)
out, _ = p.communicate(timeout=30)
print("exit code:", p.returncode)
print("last lines:", *out.strip().splitlines()[-3:], sep="\n    ")
print("docker calls:", [l.split("docker-compose.yml ")[-1].strip()[:40] for l in open(log)])
