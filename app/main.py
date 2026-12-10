import asyncio
import json
import sys
from typing import Any

import httpx

from app.clients.http_client import ResilientHTTPClient
from app.core.config import Settings
from app.core.logging_config import configure_logging
from app.models.request import LLMRequest
from app.providers.huggingface_provider import HuggingFaceProvider
from app.providers.mock_llm_provider import MockLLMProvider
from app.services.ai_service import AIService


def mock_transport_handler(request: httpx.Request) -> httpx.Response:
    payload = json.loads(request.content.decode("utf-8"))
    prompt = str(payload.get("prompt", "")).strip()
    words = prompt.split()
    content = (
        f"Simulated response for '{prompt[:60]}': "
        f"{len(words)} prompt words were received."
        if words
        else "Simulated response: an empty prompt was received."
    )
    return httpx.Response(
        200,
        json={"content": content},
        request=request,
        headers={"content-type": "application/json"},
    )


async def async_input(prompt: str) -> str:
    return await asyncio.to_thread(input, prompt)


async def run_menu() -> None:
    settings = Settings()
    logger = configure_logging(settings)
    limits = httpx.Limits(
        max_connections=settings.max_connections,
        max_keepalive_connections=settings.max_keepalive_connections,
    )
    timeout = httpx.Timeout(
        timeout=settings.total_timeout,
        connect=settings.connect_timeout,
        read=settings.read_timeout,
        write=settings.write_timeout,
        pool=settings.pool_timeout,
    )

    async with httpx.AsyncClient(
        base_url=settings.hf_base_url,
        headers={"Accept": "application/json"},
        limits=limits,
        timeout=timeout,
        follow_redirects=True,
    ) as hf_client:
        transport = ResilientHTTPClient(settings, hf_client, logger)
        hf_provider = HuggingFaceProvider(transport)
        mock_transport = httpx.MockTransport(mock_transport_handler)
        mock_provider = MockLLMProvider(
            mock_transport,
            settings,
            delay_seconds=0.05,
        )
        service = AIService(
            hf_provider,
            mock_provider,
            logger,
            http_attempt_tracker=transport,
        )

        async with mock_provider:
            while True:
                print(
                    "\n1. Fetch AI model metadata\n"
                    "2. Fetch multiple models concurrently\n"
                    "3. Generate simulated AI response\n"
                    "4. Run offline failure simulations\n"
                    "5. Compare sequential vs concurrent performance\n"
                    "6. View request statistics\n"
                    "0. Exit"
                )
                choice = (await async_input("Choose: ")).strip()

                if choice == "1":
                    model_id = (await async_input("Model ID: ")).strip()
                    if not model_id:
                        print("Model ID cannot be empty.")
                        continue
                    result = await service.fetch_model(model_id)
                    print(json.dumps(result.model_dump(mode="json"), indent=2))

                elif choice == "2":
                    raw = await async_input("Comma-separated model IDs: ")
                    model_ids = [item.strip() for item in raw.split(",") if item.strip()]
                    if not model_ids:
                        print("At least one model ID is required.")
                        continue
                    results = await service.fetch_models(model_ids)
                    print(json.dumps([item.model_dump(mode="json") for item in results], indent=2))

                elif choice == "3":
                    prompt = await async_input("Prompt: ")
                    if not prompt.strip():
                        print("Prompt cannot be empty.")
                        continue
                    try:
                        request = LLMRequest(model="mock-gpt", prompt=prompt)
                    except Exception as exc:
                        print(f"Invalid request: {exc}")
                        continue
                    result = await service.generate_response(request)
                    print(json.dumps(result.model_dump(mode="json"), indent=2))

                elif choice == "4":
                    print("Running offline failure simulations...")
                    from demos.failure_simulation import run_all_simulations

                    await run_all_simulations()

                elif choice == "5":
                    from demos.failure_simulation import run_benchmark

                    await run_benchmark()

                elif choice == "6":
                    print(json.dumps(service.statistics(), indent=2))

                elif choice == "0":
                    print("Goodbye.")
                    break
                else:
                    print("Invalid menu choice.")


def main() -> None:
    try:
        asyncio.run(run_menu())
    except KeyboardInterrupt:
        print("\nShutdown requested.")


if __name__ == "__main__":
    main()
