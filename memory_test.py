def main() -> None:
    from agent import ask, count_saved_messages, show_messages

    THREAD_A = "user-A"
    THREAD_B = "user-B"


    def chat(thread_id: str, question: str) -> None:
        """Ask a question in one thread and print only the NEW messages."""
        before = count_saved_messages(thread_id)
        result = ask(question, thread_id)
        show_messages(result, start=before)
        print(f"   (thread {thread_id} now holds {count_saved_messages(thread_id)} saved messages)")


    print("=== THREAD A, message 1: give information ===")
    chat(THREAD_A, "I know Python, FastAPI and SQL. I want to become a backend developer.")

    print()
    print("=== THREAD A, message 2: does it remember? ===")
    chat(THREAD_A, "Which skills did I just tell you that I know?")

    print()
    print("=== THREAD B, message 1: a DIFFERENT user ===")
    chat(THREAD_B, "Which skills did I tell you that I know?")

    print()
    print("=== THREAD A, message 3: memory plus a tool ===")
    chat(THREAD_A, "What am I missing to become a backend developer?")


if __name__ == "__main__":
    main()
