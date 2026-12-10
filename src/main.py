from langchain.chat_models import init_chat_model
from langgraph.checkpoint.memory import InMemorySaver
from langchain_core.runnables import RunnableConfig
from langchain.agents import create_agent
from tools import save_movie_preference, get_candidates, web_search
from langchain_core.messages import HumanMessage


from system_prompts import MOVIE_AGENT_PROMPT
from context import Context
from config import LLM_MODEL
from taste_store import fetch_user_taste

# Gemini
llm_model = init_chat_model(model= LLM_MODEL, thinking_level="high", timeout=60, max_retries=2)

# Anthropic
#llm_model = init_chat_model(model=LLM_MODEL, effort="medium", timeout=120, max_retries=2)

#myconfig: RunnableConfig = {"configurable": {"thread_id": "1"}}
myconfig: RunnableConfig = {"configurable": {"thread_id": "1"}, "recursion_limit": 25}

agent = create_agent(model = llm_model
                    , tools=[save_movie_preference, get_candidates, web_search]
                    , system_prompt = MOVIE_AGENT_PROMPT
                    , context_schema=Context
                    , checkpointer=InMemorySaver())

if __name__ == "__main__":
    context = Context(user_id="dummy")
    first_turn = True
    printed = 0 

    while True:
        user_input = input("You: ").strip()
        if user_input.lower() in {"exit", "quit"}:
            break
        if not user_input:
            continue


        messages = []
        if first_turn:
            taste = fetch_user_taste(context.user_id)

            if taste.movies:                                    # skip when there's nothing saved
                messages.append(HumanMessage(content=taste.model_dump_json()))

            first_turn = False
        messages.append(HumanMessage(content=user_input))

        result = agent.invoke(
            {"messages": messages},                             # the whole list, not just user_input
            config=myconfig,
            context=context,
        )

        
        for m in result["messages"][printed:]:
            if m.type == "ai" and m.tool_calls:
                print("TOOL CALLS:", m.tool_calls)
            elif m.type == "tool":
                print("TOOL RESULT:", m.content)
        printed = len(result["messages"])
        print("Agent:", result["messages"][-1].text)