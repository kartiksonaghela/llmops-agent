from dotenv import load_dotenv
from langfuse import get_client

from hiring_agent.app.prompts import PROMPT_LABEL, PROMPT_REGISTRY

load_dotenv()


def prompt_matches_remote(prompt_client, prompt_name: str, prompt_text: str) -> bool:
    """True if the latest version in Langfuse already has exactly this text."""
    try:

        stored_prompt = prompt_client.get_prompt(
            name=prompt_name,
            type="text",
            label=PROMPT_LABEL,
            cache_ttl_seconds=0,
        )
    except Exception:

        return False
    return stored_prompt.prompt == prompt_text


def publish_prompts() -> None:
    prompt_client = get_client()

    for prompt_name, prompt_text in PROMPT_REGISTRY.items():
        if prompt_matches_remote(prompt_client, prompt_name, prompt_text):
            print(f"{prompt_name}: no update needed; publication skipped")
            continue

        new_prompt = prompt_client.create_prompt(
            name=prompt_name,
            type="text",
            prompt=prompt_text,
        )
        print(f"{prompt_name}: published version {new_prompt.version}, labels={new_prompt.labels}")

    prompt_client.flush()


if __name__ == "__main__":
    publish_prompts()
