"""The renderer container has nothing to steal and nowhere to go (FR-041). Needs `make up`."""

import json
import subprocess

import pytest

from tests.support.harness import ROOT

pytestmark = [pytest.mark.isolation]


def compose(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


def in_renderer(script: str) -> str:
    result = compose("exec", "-T", "renderer", "node", "-e", script)
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def connect(host: str, port: int) -> str:
    return in_renderer(
        "const s=require('net').connect({host:'" + host + "',port:" + str(port) + "});"
        "s.setTimeout(3000,()=>{console.log('blocked');process.exit(0)});"
        "s.on('connect',()=>{console.log('open');process.exit(0)});"
        "s.on('error',()=>{console.log('blocked');process.exit(0)});"
    )


@pytest.mark.parametrize(
    ("host", "port"),
    [("postgres", 5432), ("api", 8000), ("mlflow", 5000), ("1.1.1.1", 443), ("example.com", 80)],
)
def test_no_connection_leaves_the_renderer(host: str, port: int) -> None:
    assert connect(host, port) == "blocked"


def test_no_secret_is_in_its_environment() -> None:
    names = json.loads(in_renderer("console.log(JSON.stringify(Object.keys(process.env)))"))
    assert not [n for n in names if any(w in n for w in ("KEY", "TOKEN", "PASSWORD", "DATABASE"))]


def test_non_root_with_a_read_only_root_and_no_mounts() -> None:
    assert in_renderer("console.log(process.getuid())") != "0"
    written = in_renderer(
        "try{require('fs').writeFileSync('/app/x','1');console.log('written')}"
        "catch(e){console.log(e.code)}"
    )
    assert written in ("EROFS", "EACCES")
    container = compose("ps", "-q", "renderer").stdout.strip()
    assert container, "the renderer is not running"
    config = json.loads(subprocess.check_output(["docker", "inspect", container], text=True))[0]
    host = config["HostConfig"]
    assert host["ReadonlyRootfs"] and not host["Binds"] and not config["Mounts"]
    assert host["Memory"] > 0 and host["PidsLimit"] > 0 and host["NanoCpus"] > 0


def variable_names(service: str) -> list[str]:
    """Names only, so a real key in a container can never reach the test output."""
    result = compose("exec", "-T", service, "sh", "-c", "env | cut -d= -f1")
    assert result.returncode == 0, result.stderr
    return result.stdout.split()


def test_the_provider_keys_reach_only_the_worker() -> None:
    for service in ("api", "renderer", "jupyter"):
        assert not [n for n in variable_names(service) if n.endswith("API_KEY")], service
    assert "ANTHROPIC_API_KEY" in variable_names("worker")


def test_a_real_render_job_works_inside_the_container() -> None:
    script = (
        "const h={'Content-Type':'application/json'};"
        "const {createHash}=require('crypto');"
        "(async()=>{const u='http://127.0.0.1:8100';"
        "const t=Buffer.from(JSON.stringify({duration:1,words:[{text:'Hi.',start:0.1,end:0.5}]}));"
        "const d=createHash('sha256').update(t).digest('hex');"
        "await fetch(u+'/blobs/'+d,{method:'PUT',body:t});"
        "const {id}=await (await fetch(u+'/jobs',{method:'POST',headers:h,"
        "body:JSON.stringify({kind:'check',fixture:true,timings:d,allowed_numbers:[]})})).json();"
        "for(;;){const j=await (await fetch(u+'/jobs/'+id)).json();"
        "if(j.status==='done'||j.status==='failed'){console.log(JSON.stringify(j));return}"
        "await new Promise(r=>setTimeout(r,200))}})()"
    )
    job = json.loads(in_renderer(script))
    assert job["status"] == "done", job
    assert job["report"]["passed"], job["report"]
