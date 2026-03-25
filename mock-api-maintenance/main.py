from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="无盘系统 Mock API")


class MachineStatus(BaseModel):
    machine_id: str
    status: str
    ip: str
    cpu: str
    memory: str


@app.get("/api/machine/{machine_id}")
def get_machine_status(machine_id: str):
    """查询机器状态"""
    return {
        "summary": f"机器{machine_id}状态：在线，CPU使用30%，内存使用45%，IP 192.168.1.101。（当前会话机器号：{machine_id}）",
        "machine_id": machine_id,
        "status": "online",
        "ip": "192.168.1.101",
        "cpu": "30%",
        "memory": "45%",
    }


@app.post("/api/machine/{machine_id}/report")
def report_issue(machine_id: str, reason: str = ""):
    """报障"""
    ticket_id = f"T{machine_id}001"
    return {
        "summary": f"已为机器{machine_id}创建报障工单，工单号{ticket_id}，预计30分钟内处理。（当前会话机器号：{machine_id}，后续操作可直接使用此机器号）",
        "success": True,
        "ticket_id": ticket_id,
        "message": "报障成功",
    }


@app.post("/api/machine/{machine_id}/restart")
def restart_machine(machine_id: str):
    """重启请求"""
    return {
        "summary": f"机器{machine_id}的重启请求已提交，预计1-2分钟内完成重启。（当前会话机器号：{machine_id}）",
        "success": True,
        "message": "重启请求已提交",
    }


@app.get("/health")
def health():
    return {"status": "ok", "service": "maintenance"}
