# Clean-machine check: a fresh Debian with only git, curl and python3 (for the hooks).
# uv installs the project's Python itself. No LaTeX, no browser: optional parts must degrade gracefully.
FROM debian:bookworm-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl git python3 \
 && rm -rf /var/lib/apt/lists/*
RUN useradd -m tester
USER tester
WORKDIR /home/tester
RUN curl -LsSf https://astral.sh/uv/install.sh | sh
ENV PATH="/home/tester/.local/bin:${PATH}"
COPY --chown=tester check.sh /home/tester/check.sh
ENTRYPOINT ["sh", "/home/tester/check.sh"]
