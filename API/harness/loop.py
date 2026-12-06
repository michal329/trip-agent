"""The agent loop for one user turn.

Call the model; while it stops with stop_reason == "tool_use", run every
tool it asked for and send all the tool_result blocks back in ONE user
message (so the model keeps making parallel calls). Other stop reasons:
  pause_turn  server-side web search hit its step limit: send the history
              (ending with the paused assistant turn) again and it resumes
  end_turn    done - return the text
  max_tokens  answer was cut off - return what we have, marked
  refusal     the model declined - return a short notice
"""
from __future__ import annotations

from . import tools, tracer

log = tracer("loop.py")
MAX_MODEL_CALLS = 15


def _text(content) -> str:
    return "\n".join(b.text for b in content if b.type == "text").strip()


def run_turn(client, history, build_request, tracker) -> str:
    for _ in range(MAX_MODEL_CALLS):
        response = client.messages.create(**build_request(history.messages()))
        history.note_prompt_tokens(tracker.add(response.usage))
        history.append("assistant", response.content)
        for block in response.content:
            if block.type == "server_tool_use":
                tracker.tool(block.name)
        log(f"stop_reason={response.stop_reason}")

        if response.stop_reason == "tool_use":
            calls = [b for b in response.content if b.type == "tool_use"]
            for block in calls:
                tracker.tool(block.name)
            history.append("user", [tools.run(b) for b in calls])
            continue
        if response.stop_reason == "pause_turn":
            continue
        if response.stop_reason == "refusal":
            return "(The model declined to answer this request.)"
        if response.stop_reason == "max_tokens":
            return _text(response.content) + "\n[answer cut off at max_tokens]"
        return _text(response.content)

    log(f"stopped after {MAX_MODEL_CALLS} model calls in one turn")
    return "(Stopped: too many steps for one turn. Please narrow the request.)"
