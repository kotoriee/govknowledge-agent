import json
from pathlib import Path

from app.services.chat_service import process_chat
from app.graph.tools import search_knowledge_base


def run_evaluation(
    eval_file: str = "data/eval/qa.jsonl", report_path: str | None = None
) -> dict:
    eval_path = Path(eval_file)
    if not eval_path.exists():
        return {"error": f"评测文件不存在: {eval_file}"}

    qa_pairs = []
    with open(eval_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                qa_pairs.append(json.loads(line))

    results = []
    hit_count = 0
    retrieval_total = 0
    cite_valid_count = 0
    cite_total = 0
    refused_ok = 0
    refused_total = 0
    context_ok = 0
    multi_turn_total = 0

    for i, qa in enumerate(qa_pairs):
        q = qa["question"]
        expected_ids = set(qa.get("expected_doc_ids", []))
        q_type = qa.get("type", "single_doc")

        session_id = qa.get("session_id")
        thread_id = f"eval-session-{session_id}" if session_id else f"eval-{i}"

        resp = process_chat(thread_id, q)

        result = {
            "question": q,
            "expected_doc_ids": list(expected_ids),
            "type": q_type,
            "status": resp["status"],
            "answer": resp["answer"][:100],
        }

        # retrieval hit@5
        retrieved_ids = set(resp.get("trace", {}).get("retrieved_doc_ids", []))
        if expected_ids and expected_ids.issubset(retrieved_ids):
            retrieval_total += 1
            hit_count += 1
            result["hit"] = True
        elif expected_ids:
            retrieval_total += 1
            result["hit"] = False
            result["missing_ids"] = list(expected_ids - retrieved_ids)

        # citation validation
        if resp["citations"]:
            cite_total += len(resp["citations"])
            if resp["status"] == "grounded":
                cite_valid_count += len(resp["citations"])

        # out-of-domain refusal
        if q_type == "out_of_domain":
            refused_total += 1
            if resp["status"] == "refused":
                refused_ok += 1
                result["refused_correctly"] = True
            else:
                result["refused_correctly"] = False

        # multi-turn context
        if q_type == "multi_turn":
            result["context_ok"] = None
            if session_id is not None and qa.get("turn", 0) > 1:
                multi_turn_total += 1
                keywords = qa.get("expected_answer_keywords", [])
                context_matched = bool(keywords) and all(
                    keyword in resp["answer"] for keyword in keywords
                )
                if context_matched:
                    context_ok += 1
                    result["context_ok"] = True
                else:
                    result["context_ok"] = False

        results.append(result)

    single_doc_count = sum(1 for q in qa_pairs if q.get("type") == "single_doc")
    multi_turn_count = multi_turn_total
    ood_count = refused_total

    report = {
        "total_questions": len(qa_pairs),
        "single_doc": single_doc_count,
        "multi_turn": multi_turn_count,
        "out_of_domain": ood_count,
        "retrieval_hit_at_5": f"{hit_count}/{retrieval_total} ({hit_count/retrieval_total*100:.1f}%)" if retrieval_total else "N/A",
        "citation_valid_rate": f"{cite_valid_count}/{cite_total} ({cite_valid_count/cite_total*100:.1f}%)" if cite_total else "N/A",
        "refusal_rate": f"{refused_ok}/{ood_count} ({refused_ok/ood_count*100:.1f}%)" if ood_count else "N/A",
        "multi_turn_context_rate": f"{context_ok}/{multi_turn_count} ({context_ok/multi_turn_count*100:.1f}%)" if multi_turn_count else "N/A",
        "details": results,
    }

    if report_path is None:
        _save_report(report)
    else:
        _save_report(report, report_path)
    return report


def _save_report(report: dict, report_path: str = "reports/eval_report.md"):
    md = []
    md.append("# 评测报告\n")
    md.append(f"总问题数: {report['total_questions']}")
    md.append(f"单文档: {report['single_doc']}")
    md.append(f"多轮: {report['multi_turn']}")
    md.append(f"库外: {report['out_of_domain']}\n")
    md.append(f"## 核心指标\n")
    md.append(f"- Retrieval Hit@5: {report['retrieval_hit_at_5']}")
    md.append(f"- 引用有效率: {report['citation_valid_rate']}")
    md.append(f"- 拒答率: {report['refusal_rate']}")
    md.append(f"- 多轮上下文保持率: {report['multi_turn_context_rate']}\n")
    md.append(f"## 详细结果\n")
    for d in report.get("details", []):
        md.append(f"- [{d['type']}] {d['question'][:40]}... → {d['status']} | Hit: {d.get('hit', 'N/A')}")
    md.append("\n---\n")
    md.append("*本报告由自动评测生成*")

    output = Path(report_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(md), encoding="utf-8")
