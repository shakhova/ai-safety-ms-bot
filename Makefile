.PHONY: install run simulate mcp-server

install:
	uv pip install -r requirements.txt

run:
	uv run uvicorn src.app:app --reload --port 8080

simulate:
	uv run python -m src.main_agents

mcp-server:
	uv run python src/sandbox_mcp_server.py
