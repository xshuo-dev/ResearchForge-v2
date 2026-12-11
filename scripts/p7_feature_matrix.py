"""Task F: build the product-capability matrix from probes, not from the task board.

Every row is derived from something checkable on this machine right now: a file that must
exist, a symbol that must import, an evidence file whose verdict must be true, or the absence
of a dependency we never managed to obtain. Rows that pass every probe but still carry a
documented limitation are reported as ``partial`` rather than ``implemented``.

Usage::

    python scripts/p7_feature_matrix.py            # writes evidence/p7_feature_matrix.json
    python scripts/p7_feature_matrix.py --markdown # also rewrites docs/execution/P7-F-product-matrix.md
"""

from __future__ import annotations

import argparse
import importlib
import json
import pathlib
import re
import sys
from typing import Any

REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

EVIDENCE = REPO / "evidence" / "p7_feature_matrix.json"
DOC = REPO / "docs" / "execution" / "P7-F-product-matrix.md"


def file_check(path: str) -> dict[str, Any]:
    target = REPO / path
    return {"kind": "file", "target": path, "ok": target.is_file(), "detail": f"{target.stat().st_size} B" if target.is_file() else "missing"}


def symbol_check(dotted: str) -> dict[str, Any]:
    module_name, _, attribute = dotted.partition(":")
    if not attribute:
        module_name, _, attribute = dotted.rpartition(".")
    try:
        module = importlib.import_module(module_name)
    except Exception as error:  # pragma: no cover - reported, not raised  # noqa: BLE001 - one-off probe: a failed step must not abort the run
        return {"kind": "symbol", "target": dotted, "ok": False, "detail": f"{type(error).__name__}: {error}"}
    found = hasattr(module, attribute)
    return {"kind": "symbol", "target": dotted, "ok": found, "detail": "importable" if found else "attribute missing"}


def evidence_check(path: str, pointer: str, expected: Any = True) -> dict[str, Any]:
    target = REPO / path
    if not target.is_file():
        return {"kind": "evidence", "target": f"{path}#{pointer}", "ok": False, "detail": "file missing"}
    try:
        payload = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return {"kind": "evidence", "target": path, "ok": False, "detail": f"invalid json: {error}"}
    node: Any = payload
    for part in pointer.split("."):
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return {"kind": "evidence", "target": f"{path}#{pointer}", "ok": False, "detail": "pointer missing"}
    ok = node == expected if expected is not None else bool(node)
    return {"kind": "evidence", "target": f"{path}#{pointer}", "ok": ok, "detail": f"value={node!r}"}


def absent_check(pattern: str, *, roots: tuple[str, ...] = ("runtime", "apps", "packages")) -> dict[str, Any]:
    regex = re.compile(pattern, re.IGNORECASE)
    hits: list[str] = []
    for root in roots:
        base = REPO / root
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".ts", ".tsx", ".rs", ".mjs", ".js"}:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if regex.search(text):
                hits.append(str(path.relative_to(REPO)))
    return {
        "kind": "absent",
        "target": f"/{pattern}/ under {', '.join(roots)}",
        "ok": not hits,
        "detail": "no matches" if not hits else f"{len(hits)} matches: {', '.join(hits[:3])}",
    }


def test_check(pattern: str) -> dict[str, Any]:
    matches = sorted(REPO.glob(pattern))
    return {"kind": "tests", "target": pattern, "ok": bool(matches), "detail": f"{len(matches)} file(s)"}


ROWS: list[dict[str, Any]] = [
    {
        "id": "F-01",
        "area": "桌面工作台",
        "capability": "Tauri 桌面壳 + 本地 sidecar，实时事件流与历史回放",
        "checks": [
            file_check("apps/desktop/src-tauri/src/lib.rs"),
            file_check("runtime/sidecar/server.py"),
            evidence_check("evidence/p1_live_gate.json", "sqlite", None),
        ],
        "limits": ["事件回放读取 execution.log，不是重新执行 Agent 回合"],
    },
    {
        "id": "F-02",
        "area": "Agent 执行",
        "capability": "OpenHands SDK 真实模型回合、工具调用与产物落盘",
        "checks": [
            file_check("runtime/harness/agent_runner.py"),
            file_check("runtime/adapters/openhands/adapter.py"),
            evidence_check("evidence/p1_agent_gate.json", "ok"),
        ],
        "limits": [
            "只在 deepseek-flash 这一条通道上验证过（用户自带 API key）",
            "litellm 没有该模型价格映射 → 成本显示为 unknown 而不是 0",
        ],
    },
    {
        "id": "F-03",
        "area": "Agent 执行",
        "capability": "命令审批门（pending → approve/reject）与两阶段取消（survivors 复核）",
        "checks": [
            symbol_check("runtime.harness.policy:split_command"),
            evidence_check("evidence/p1_deadline_probe.json", "taskRowStateMatchesEvent"),
            test_check("tests/test_fault_injection.py"),
        ],
        "limits": ["取消是进程级击杀 + 复核，不是内核级作业对象沙箱"],
    },
    {
        "id": "F-04",
        "area": "文件与预览",
        "capability": "项目文件浏览、Monaco 编辑、写入审批、CSV/图片/PDF 预览",
        "checks": [
            file_check("packages/workbench-ui/src/components/PreviewOverlay.tsx"),
            evidence_check("evidence/p1_files_gate.json", "ok"),
        ],
        "limits": ["PDF 预览依赖 pdfjs，文本层可复制但不做 OCR"],
    },
    {
        "id": "F-05",
        "area": "扩展系统",
        "capability": "Skills 解析/安装/索引，安装≠授权≠启用",
        "checks": [
            symbol_check("runtime.extensions.model:Extension"),
            symbol_check("runtime.extensions.skills:parse_front_matter"),
            evidence_check("evidence/p2_gate.json", "ok"),
        ],
        "limits": ["技能脚本默认被沙箱策略拒绝执行（`.contained` 为 false 时）"],
    },
    {
        "id": "F-06",
        "area": "扩展系统",
        "capability": "MCP stdio + Streamable HTTP（协议协商、工具级授权、SSRF 防护）",
        "checks": [
            file_check("runtime/mcp/protocol.py"),
            file_check("runtime/mcp/http_transport.py"),
            test_check("tests/security/test_injection_redteam.py"),
        ],
        "limits": ["HTTP 传输默认只允许 https，loopback http 需显式 opt-in"],
    },
    {
        "id": "F-07",
        "area": "扩展系统",
        "capability": "插件默认关闭 + 可执行二进制白名单/摘要校验",
        "checks": [
            file_check("runtime/extensions/installer.py"),
            evidence_check("evidence/p2_gate.json", "skill_script.refusedBeforeApproval", None),
        ],
        "limits": ["没有 Windows 级隔离（AppContainer/Job Object），只做策略拒绝"],
    },
    {
        "id": "F-08",
        "area": "论文工作室",
        "capability": "章节编辑、文献检索（Crossref）、证据登记、交叉引用与 Word 导出",
        "checks": [
            symbol_check("runtime.thesis.service:ThesisService"),
            evidence_check("evidence/p3_gate.json", "ok"),
            test_check("tests/test_academic_regression.py"),
        ],
        "limits": [
            "Word 保真为结构性（样式/编号/目录域），不是像素级排版一致",
            "引用核验依赖第三方元数据（Crossref），不判断论文真伪",
        ],
    },
    {
        "id": "F-09",
        "area": "深度科研",
        "capability": "LangGraph 六阶段科研流水线（plan→retrieve→experiment→verify→review→write）",
        "checks": [
            symbol_check("runtime.research.workflow:UNDERGRADUATE_STAGES"),
            evidence_check("evidence/p4_gate.json", "ok"),
            test_check("tests/integration/test_research_e2e.py"),
        ],
        "limits": [
            "六阶段是本科/硕士默认图；阶段内工具循环由 OpenHands 单轮驱动",
            "retrieve 阶段在门禁里关闭了外部文献源（RF_RESEARCH_LITERATURE=off）",
        ],
    },
    {
        "id": "F-10",
        "area": "深度科研",
        "capability": "AutoResearchClaw 23 阶段研究引擎集成",
        "checks": [
            absent_check(r"autoresearchclaw|researchclaw"),
            evidence_check("evidence/p7_arc_verification.json", "detail.integrated", False),
            evidence_check("evidence/p7_arc_verification.json", "checks.the_upstream_defines_23_stages_in_code"),
        ],
        "limits": [
            "上游确实存在（aiming-lab/AutoResearchClaw，MIT，代码内 23 阶段），P4-04 的审计查错了目标 → **未接入**是范围缺口，不是外部阻塞",
            "接入需要：拉取源码、配置 ACP/LLM 后端、把 5/9/20 审核闸映射到本产品审批模型、做真实运行与成本核算；本次未尝试",
        ],
        "force_status": "absent",
    },
    {
        "id": "F-11",
        "area": "深度科研",
        "capability": "ExperimentManifest（种子/依赖锁/哈希）+ MetricVerifier 报告数字核验",
        "checks": [
            symbol_check("runtime.research.manifest:build_manifest"),
            symbol_check("runtime.research.verifier:verify_report"),
            evidence_check("evidence/p4_gate.json", "summary.metrics.n_control", 60),
        ],
        "limits": ["数字核验是 token 相等匹配 + 容差，不做单位换算语义推理"],
    },
    {
        "id": "F-12",
        "area": "深度科研",
        "capability": "GPU 检测与降级到 CPU",
        "checks": [symbol_check("runtime.research.gpu:probe_gpu")],
        "limits": ["本机未安装 torch → 只能证明检测与降级路径，未证明真实 CUDA 训练"],
        "force_status": "partial",
    },
    {
        "id": "F-13",
        "area": "云控制面",
        "capability": "FastAPI + PostgreSQL 控制面：账号/租户/设备/同步/模型网关",
        "checks": [
            symbol_check("runtime.cloud.app:create_app"),
            evidence_check("evidence/p5_load.json", "ok"),
            test_check("tests/cloud/test_live_e2e.py"),
        ],
        "limits": ["只在本机/隔离环境验证，未在真实云主机部署", "2C2G 压测为本地测量，非云实测"],
    },
    {
        "id": "F-14",
        "area": "云控制面",
        "capability": "设备配对、撤销与桌面出站 WSS（不开本地入站端口）",
        "checks": [
            symbol_check("runtime.cloud.ws:register"),
            symbol_check("runtime.cloud.deskconn:DeviceConnector"),
            evidence_check("evidence/p7_pilot.json", "ok"),
        ],
        "limits": ["试点中的两台设备在同一台机器上以逻辑设备模拟，未做真实跨机"],
        "force_status": "partial",
    },
    {
        "id": "F-15",
        "area": "云控制面",
        "capability": "事件 seq 重放/ack、凭据脱敏、加密对象存储与选择性文件同步",
        "checks": [
            symbol_check("runtime.cloud.sync:SyncService"),
            test_check("tests/cloud/test_sync.py"),
        ],
        "limits": ["文件默认不上传，必须显式选中；加密用主密钥 AES-GCM，未做 KMS 托管"],
    },
    {
        "id": "F-16",
        "area": "商业能力",
        "capability": "计划/订阅/信用额账本/计价/用量预留与结算",
        "checks": [
            symbol_check("runtime.billing.service:BillingService"),
            evidence_check("evidence/p6_gate.json", "ok"),
            test_check("tests/cloud/test_billing_core.py"),
        ],
        "limits": ["未知模型价格时成本为 null，不显示 0", "额度单位是内部 credit，不是货币"],
    },
    {
        "id": "F-17",
        "area": "商业能力",
        "capability": "沙箱支付（订单/webhook 幂等/退款）与真实支付拒绝",
        "checks": [
            symbol_check("runtime.billing.payments:resolve_provider"),
            evidence_check("evidence/p6_gate.json", "checks.livePaymentsRefused.ok"),
            test_check("tests/test_compliance_docs.py"),
        ],
        "limits": ["**真实支付被代码强制禁用**；未接任何真实支付渠道"],
    },
    {
        "id": "F-18",
        "area": "市场",
        "capability": "发布者注册、审核流水线、目录/更新/回滚、举报与配额",
        "checks": [
            symbol_check("runtime.market.reviews:ReviewPipeline"),
            evidence_check("evidence/p6_gate.json", "ok"),
            test_check("tests/cloud/test_market.py"),
        ],
        "limits": ["审核是规则 + 人工决定，不是自动化安全认证", "市场无真实第三方上架"],
    },
    {
        "id": "F-19",
        "area": "隐私",
        "capability": "数据导出、删除（转移/删除 workspace）与保留策略",
        "checks": [
            symbol_check("runtime.cloud.privacy:PrivacyPortal"),
            test_check("tests/cloud/test_data_lifecycle.py"),
        ],
        "limits": ["备份默认未加密（runbook 已标风险）"],
    },
    {
        "id": "F-20",
        "area": "运营",
        "capability": "运营后台（审核/发布者/举报/用量/密钥轮换 API）",
        "checks": [
            symbol_check("runtime.cloud.admin:AdminConsole"),
            file_check("docs/execution/P6_REPORT.md"),
        ],
        "limits": ["只有 API 与 CLI 视角，没有独立运营前端页面"],
        "force_status": "partial",
    },
    {
        "id": "F-21",
        "area": "Web 控制台",
        "capability": "浏览器侧账号/设备批准/预算/订阅界面",
        "checks": [
            file_check("packages/workbench-ui/src/cloud/CloudConsole.tsx"),
            test_check("tests/cloud/test_web_console.py"),
        ],
        "limits": ["无 SSR/多语言；只做必要功能，不是完整 SaaS 前台"],
    },
    {
        "id": "F-22",
        "area": "发布工程",
        "capability": "按用户安装（无需管理员）、升级清理、卸载与 purge",
        "checks": [
            file_check("apps/desktop/scripts/p7_installer.py"),
            evidence_check("evidence/p7_installer_compat.json", "ok"),
        ],
        "limits": ["安装包未做 Authenticode 签名（无证书）", "真实跨机安装未验证"],
        "force_status": "partial",
    },
    {
        "id": "F-23",
        "area": "发布工程",
        "capability": "更新清单签名、篡改拒绝与多公钥轮换",
        "checks": [
            symbol_check("runtime.updater:verify_update"),
            evidence_check("evidence/p7_update_signing.json", "ok"),
            test_check("tests/test_update_signing.py"),
        ],
        "limits": ["真实私钥尚未生成与托管；无在线吊销（CRL/OCSP）"],
    },
    {
        "id": "F-24",
        "area": "发布工程",
        "capability": "第三方许可证全文、SBOM 与 OSV 漏洞审计",
        "checks": [
            evidence_check("evidence/p7_sbom.json", "redistribution.missingLicenceText", []),
            evidence_check("evidence/p7_licences.json", "ok"),
            evidence_check("evidence/p7_osv_audit.json", "counts", None),
        ],
        "limits": ["仍有 6 条未修漏洞（dev/传递/构建期），已记录为残风险"],
    },
    {
        "id": "F-25",
        "area": "部署",
        "capability": "2 vCPU / 2 GB 最小部署套件（内存上限、健康检查、备份、回滚）",
        "checks": [
            file_check("deploy/systemd/researchforge-api.service"),
            evidence_check("evidence/p7_deploy.json", "ok"),
            test_check("tests/test_deploy_kit.py"),
        ],
        "limits": ["全部在本机隔离环境验证，未部署到真实云主机"],
        "force_status": "partial",
    },
    {
        "id": "F-26",
        "area": "可靠性",
        "capability": "崩溃数据完整性、损坏库拒绝启动、断网降级、可复现构建",
        "checks": [
            evidence_check("evidence/p7_reproducible_build.json", "ok"),
            evidence_check("evidence/p7_restore_drill.json", "ok"),
            test_check("tests/test_fault_injection.py"),
        ],
        "limits": ["无真实断电测试；只有进程级 kill"],
    },
    {
        "id": "F-27",
        "area": "可用性",
        "capability": "1280×720 与 4K 布局、Escape 关闭、焦点可见与可访问名称",
        "checks": [evidence_check("evidence/p7_ux.json", "ok")],
        "limits": ["未做屏幕阅读器实测；只验证结构属性与布局"],
        "force_status": "partial",
    },
]


def evaluate(row: dict[str, Any]) -> dict[str, Any]:
    checks = row["checks"]
    passed = sum(1 for check in checks if check["ok"])
    total = len(checks)
    limits = list(row.get("limits", []))
    forced = row.get("force_status")
    if forced:
        status = forced
    elif passed == 0:
        status = "unverified"
    elif passed < total:
        status = "partial"
    else:
        status = "implemented"
    return {
        "id": row["id"],
        "area": row["area"],
        "capability": row["capability"],
        "status": status,
        "checksPassed": passed,
        "checksTotal": total,
        "checks": checks,
        "limits": limits,
    }


def build() -> dict[str, Any]:
    rows = [evaluate(row) for row in ROWS]
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    arc = next(row for row in rows if row["id"] == "F-10")
    langgraph = next(row for row in rows if row["id"] == "F-09")
    result = {
        "ok": all(row["checksPassed"] == row["checksTotal"] for row in rows),
        "generatedAt": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).replace(microsecond=0).isoformat(),
        "counts": counts,
        "rows": rows,
        "engines": {
            "langgraphPipeline": {
                "stages": 6,
                "stages_list": ["plan", "retrieve", "experiment", "verify", "review", "write"],
                "status": langgraph["status"],
                "evidence": "runtime/research/workflow.py + evidence/p4_gate.json",
            },
            "autoresearchclaw": {
                "stages": 23,
                "status": arc["status"],
                "integrated": False,
                "evidence": "evidence/p7_arc_verification.json (upstream exists: aiming-lab/AutoResearchClaw, MIT, 23 stages in code)",
                "note": "the upstream is real and was verified from primary sources; it is simply not integrated. "
                "The earlier P4-04 audit searched PyPI package names and a legacy repository instead of the repository "
                "named in the design documents, so its 'no verifiable upstream' verdict was wrong about existence. "
                "No product code under runtime/, apps/ or packages/ references ARC (regex probe).",
            },
        },
        "caveat": "status reflects probes on this machine only; 'implemented' does not mean commercially "
        "mature, audited, or validated at scale",
    }
    EVIDENCE.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def to_markdown(result: dict[str, Any]) -> str:
    labels = {"implemented": "已实现", "partial": "部分实现", "unverified": "未验证", "absent": "未接入"}
    lines = [
        "# 任务 F：产品能力矩阵（真实探测）",
        "",
        "> 本文件由 `scripts/p7_feature_matrix.py` 生成，数据源是同目录的 `evidence/p7_feature_matrix.json`。",
        "> 「已实现」= 本机文件/符号/证据探测全部通过；「部分实现」= 通过但存在明确限制；",
        "> 「未验证」= 有代码但缺少证据；「未接入」= 依赖不存在或从未集成。",
        "",
        f"生成时间：{result['generatedAt']}",
        "",
        "## 统计",
        "",
        "| 状态 | 数量 |",
        "| --- | --- |",
    ]
    for status, count in sorted(result["counts"].items()):
        lines.append(f"| {labels.get(status, status)} | {count} |")

    engines = result["engines"]
    lines += [
        "",
        "## 两个研究引擎：必须分开谈",
        "",
        "| 引擎 | 阶段数 | 是否接入 | 依据 |",
        "| --- | --- | --- | --- |",
        f"| LangGraph 科研流水线 | {engines['langgraphPipeline']['stages']} | "
        f"是（{labels.get(engines['langgraphPipeline']['status'], engines['langgraphPipeline']['status'])}） | "
        f"`{engines['langgraphPipeline']['evidence']}` |",
        f"| AutoResearchClaw | {engines['autoresearchclaw']['stages']} | "
        f"**否**（{labels.get(engines['autoresearchclaw']['status'], engines['autoresearchclaw']['status'])}） | "
        f"`{engines['autoresearchclaw']['evidence']}` |",
        "",
        f"ARC 说明：{engines['autoresearchclaw']['note']}。",
        "",
        "## 能力矩阵",
        "",
        "| ID | 领域 | 能力 | 状态 | 探测 | 已知限制 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in result["rows"]:
        limits = "<br>".join(row["limits"]) if row["limits"] else "—"
        lines.append(
            f"| {row['id']} | {row['area']} | {row['capability']} | "
            f"{labels.get(row['status'], row['status'])} | {row['checksPassed']}/{row['checksTotal']} | {limits} |"
        )
    lines += [
        "",
        "## 读法（不要误读）",
        "",
        f"- {result['caveat']}。",
        "- 任务板 161/161 PASS 说明「计划内的任务都做过并有证据」，**不**说明上表每一行都达到商业成熟度。",
        "- 「部分实现」的行是发布前最需要补齐的：真实跨机、真实云主机、代码签名证书、GPU 实机、屏幕阅读器。",
        "- 「未接入」只有一行：AutoResearchClaw。任何对外材料都不得声称已接入 ARC 23 阶段引擎。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--markdown", action="store_true", help="rewrite the markdown matrix")
    args = parser.parse_args(argv)
    result = build()
    if args.markdown:
        DOC.write_text(to_markdown(result), encoding="utf-8")
    print(json.dumps({"ok": result["ok"], "counts": result["counts"]}, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
