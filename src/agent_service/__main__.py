"""`python -m agent_service`: same as the `agent-service` command, without the .exe launcher
(useful where Windows Application Control blocks unsigned executables)."""

from agent_service import main

main()
