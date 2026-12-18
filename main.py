"""Run the evidence-first paper pipeline locally or from a notebook."""
from modules.pipeline import run_pipeline, render_markdown, export_docx, export_json

def run_demo(topic: str, resume: bool = True):
    session = run_pipeline(topic, resume=resume)
    print("\nPIPELINE STATUS")
    for stage, status in session.get("stage_status", {}).items():
        print(f"{stage}: {status}")
    print(f"Paper quality: {session.get('quality_status', 'not checked')}")
    if session.get("markdown"):
        print("\n" + session["markdown"])
        export_json(session, f"{session['session_id']}.json")
        print(f"\nSaved session: {session['session_id']}.json")
        docx_path = export_docx(session["paper"], f"{session['session_id']}.docx")
        if docx_path:
            print(f"Saved paper: {docx_path}")
    elif session.get("report"):
        print(session["report"].get("summary", {}))
    return session

if __name__ == "__main__":
    topic = input("Research topic: ")
    resume = input("Resume a previous run for this topic? Type yes to resume; press Enter to start fresh: ").strip().lower() in {"y", "yes"}
    run_demo(topic, resume=resume)
