FROM python:3.11-slim
WORKDIR /srv
COPY mcp_local/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/shared_activities shared_activities
COPY mcp_local mcp_local
USER 65534
CMD ["uvicorn", "mcp_local.server:from_environment", "--factory", "--host", "0.0.0.0", "--port", "8765", "--no-access-log", "--timeout-keep-alive", "5"]
