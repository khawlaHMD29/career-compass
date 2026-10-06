import sys
import uuid

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from agent import ask, count_saved_messages
from confirm_cli import ask_reply, print_profile
from cv_reader import load_cv_text
from profile_builder import build_profile
from profile_confirm import LEVELS, ROLES, build_graph, waiting_payload
from profile_store import forget_profile, get_confirmed_profile, save_confirmed_profile

# Makes the Windows terminal print accents and symbols without crashing.
sys.stdout.reconfigure(encoding="utf-8")

HELP_TEXT = """Commands:
  /cv <file>       build a profile from a CV file, review it, and save it for this thread
  /profile         type a profile by hand (role, level, skills) and save it for this thread
  /myprofile       show the confirmed profile of this thread
  /forget          delete the confirmed profile of this thread
  /new             start a fresh conversation (a new thread, with no profile)
  /thread <name>   switch to a thread by name (creates it if it doesn't exist)
  /threads         list the threads used in this session
  /state           show how many messages the current thread has saved
  /tools           turn the display of tool calls on or off
  /help            show this help
  /quit            leave the chat
Anything else you type is sent to CareerCompass."""


def read_line(prompt: str):
    """Read one line. Returns None if the input is closed (Ctrl+C or Ctrl+Z)."""
    try:
        return input(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        return None


def show_profile(profile: dict) -> None:
    print("   target_role:     ", profile["target_role"])
    print("   experience_level:", profile["experience_level"])
    print("   skills:          ", profile["skills"])


def cv_flow(path: str, thread_id: str) -> None:
    """Read a CV, build a profile, ask the user to confirm it, and save it."""
    try:
        cv = load_cv_text(path)
    except ValueError as error:
        print("Could not read the CV:", error)
        return

    print(f"Building a profile from {path} ...")
    print("(this sends the CV text to Google's Gemini API)")
    try:
        built = build_profile(cv)
    except Exception as error:
        print(f"[error] {type(error).__name__}: {str(error)[:200]}")
        return

    # A fresh graph and a fresh thread for this one review.
    graph = build_graph(InMemorySaver())
    config = {"configurable": {"thread_id": f"cv-confirm-{uuid.uuid4().hex[:8]}"}}
    first = graph.invoke(
        {
            "proposed": built.profile.model_dump(),
            "warnings": built.warnings,
            "needs_review": built.needs_review,
            "decision": "",
            "confirmed_profile": {},
            "log": [],
        },
        config,
    )
    payload = waiting_payload(first)
    if payload is None:
        print("The review did not start. Nothing was saved.")
        return

    print()
    print(payload["question"])
    print_profile(payload["profile"])
    print("   needs_review:    ", payload["needs_review"])
    print("   warnings:")
    for warning in payload["warnings"] or ["(none)"]:
        print("      -", warning)
    print()

    reply = ask_reply(payload["profile"])
    final = graph.invoke(Command(resume=reply), config)
    print("Decision:", final["decision"])

    if not final["confirmed_profile"]:
        print("Nothing was saved.")
        return
    try:
        saved = save_confirmed_profile(thread_id, final["confirmed_profile"])
    except ValueError as error:
        print("The profile was not saved:", error)
        return
    print(f"Saved for thread {thread_id}:")
    show_profile(saved)
    print("You can now ask CareerCompass which jobs fit your profile.")


def manual_profile_flow(thread_id: str) -> None:
    """Let the user type a profile by hand. Typing it IS the confirmation."""
    role = read_line(f"target_role {sorted(ROLES)} > ")
    if role is None:
        return
    level = read_line(f"experience_level {sorted(LEVELS)} > ")
    if level is None:
        return
    skills = read_line("skills, separated by commas > ")
    if skills is None:
        return
    try:
        saved = save_confirmed_profile(
            thread_id,
            {
                "target_role": role.lower(),
                "experience_level": level.lower(),
                "skills": [item.strip() for item in skills.split(",")],
            },
        )
    except ValueError as error:
        print("The profile was not saved:", error)
        return
    print(f"Saved for thread {thread_id}:")
    show_profile(saved)


def print_new_messages(result: dict, start: int, show_tools: bool) -> None:
    """Print what the agent did since message number `start`."""
    for message in result["messages"][start:]:
        if message.type == "ai":
            if show_tools:
                for call in message.tool_calls:
                    print(f"   [tool call] {call['name']}({call['args']})")
            if message.text:
                print(f"\nCareerCompass> {message.text}\n")
        elif message.type == "tool" and show_tools:
            preview = message.text.replace("\n", " | ")
            if len(preview) > 150:
                preview = preview[:150] + "..."
            print(f"   [tool result] {preview}")


def main() -> None:
    thread_counter = 1
    thread_id = "user-1"
    threads_used = [thread_id]
    show_tools = True

    print("CareerCompass AI - type /help for commands, /quit to leave.")
    print("Memory and profiles live in RAM only: everything is forgotten when you quit.\n")

    while True:
        text = read_line(f"[{thread_id}] You> ")
        if text is None:
            print("\nBye!")
            break
        if not text:
            continue

        if text.startswith("/"):
            parts = text.split(maxsplit=1)
            command = parts[0].lower()
            argument = parts[1].strip() if len(parts) > 1 else ""

            if command in ("/quit", "/exit"):
                print("Bye!")
                break
            elif command == "/help":
                print(HELP_TEXT)
            elif command == "/cv":
                if not argument:
                    print("Usage: /cv <file>   for example: /cv sample_cv.txt")
                else:
                    cv_flow(argument.strip('"'), thread_id)
            elif command == "/profile":
                manual_profile_flow(thread_id)
            elif command == "/myprofile":
                profile = get_confirmed_profile(thread_id)
                if profile is None:
                    print("No confirmed profile in this thread. Use /cv <file> or /profile.")
                else:
                    show_profile(profile)
            elif command == "/forget":
                if forget_profile(thread_id):
                    print("The profile of this thread was deleted.")
                else:
                    print("This thread has no profile.")
            elif command == "/new":
                thread_counter += 1
                while f"user-{thread_counter}" in threads_used:
                    thread_counter += 1
                thread_id = f"user-{thread_counter}"
                threads_used.append(thread_id)
                print(f"Started a fresh conversation: {thread_id}")
            elif command == "/thread":
                if not argument:
                    print("Usage: /thread <name>   for example: /thread user-1")
                else:
                    thread_id = argument
                    if thread_id not in threads_used:
                        threads_used.append(thread_id)
                    print(f"Switched to thread: {thread_id}")
            elif command == "/threads":
                for name in threads_used:
                    marker = "  <- current" if name == thread_id else ""
                    has_profile = "yes" if get_confirmed_profile(name) else "no"
                    print(f"  {name}: {count_saved_messages(name)} saved messages, profile: {has_profile}{marker}")
            elif command == "/state":
                print(f"Thread {thread_id} holds {count_saved_messages(thread_id)} saved messages.")
            elif command == "/tools":
                show_tools = not show_tools
                print("Tool display is now", "ON" if show_tools else "OFF")
            else:
                print("Unknown command. Type /help.")
            continue

        before = count_saved_messages(thread_id)
        try:
            result = ask(text, thread_id)
        except Exception as error:
            print(f"\n[error] {type(error).__name__}: {str(error)[:200]}")
            print("Your message may not have been saved. Try again in a moment.\n")
            continue

        print_new_messages(result, before, show_tools)


if __name__ == "__main__":
    main()