def main() -> None:
    from dotenv import load_dotenv
    from langchain_core.messages import HumanMessage, SystemMessage
    from langchain_google_genai import ChatGoogleGenerativeAI

    # Import the system prompt we wrote in prompts.py
    from prompts import SYSTEM_PROMPT

    # 1. Read the .env file so GOOGLE_API_KEY is available.
    load_dotenv()

    # 2. Create the chat model (same settings as last step).
    MODEL_NAME = "gemini-3.5-flash-lite"
    model = ChatGoogleGenerativeAI(
        model=MODEL_NAME,
        timeout=60,
        max_retries=3,
    )

    # 3. The career question we'll ask.
    career_question = (
        "I know Python and SQL. What should I learn next to become a backend developer?"
    )

    # --- Test 1: NO system prompt ---
    print("=== TEST 1: career question WITHOUT the system prompt ===")
    response_1 = model.invoke([HumanMessage(content=career_question)])
    print(response_1.text)
    print()

    # --- Test 2: WITH the system prompt ---
    print("=== TEST 2: career question WITH the system prompt ===")
    response_2 = model.invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=career_question),
        ]
    )
    print(response_2.text)
    print()

    # --- Test 3: off-topic question WITH the system prompt ---
    print("=== TEST 3: off-topic question WITH the system prompt ===")
    response_3 = model.invoke(
        [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content="Give me a recipe for chocolate cake."),
        ]
    )
    print(response_3.text)


if __name__ == "__main__":
    main()
