"""
display/banner.py

ASCII banner for RedTeam Crucible, printed at the start of a /redteam pipeline run
or a `main.py` CLI invocation. Pure presentation, no logic.
"""

from rich.console import Console
from rich.text import Text

console = Console()

BANNER = r"""
########  ######## ######## ######## ######    ###    ##     ##
##     ## ##       ##       ##      ##    ##  ## ##   ###   ###
##     ## ##       ##       ##      ##       ##   ##  #### ####
########  ######   ######   ######   ######  ##     ## ## ### ##
##   ##   ##       ##       ##           ##  ######### ##     ##
##    ##  ##       ##       ##      ##    ## ##     ## ##     ##
##     ## ######## ##       ##       ######  ##     ## ##     ##

  ######  ########  ##     ##  ######  #### ########  ##       ########
 ##    ## ##     ## ##     ## ##    ##  ##  ##     ## ##       ##
 ##       ##     ## ##     ## ##        ##  ##     ## ##       ##
 ##       ########  ##     ## ##        ##  ########  ##       ######
 ##       ##   ##   ##     ## ##        ##  ##     ## ##       ##
 ##    ## ##    ##  ##     ## ##    ##  ##  ##     ## ##       ##
  ######  ##     ##  #######   ######  #### ########  ######## ########

         Adversarial Multi-Agent Reasoning System
       Attack . Defend . Loop . Converge . Harden . Ship
"""


def print_banner() -> None:
    console.print(Text(BANNER, style="bold red"))
    console.print(
        "[dim]Patterns: Agentic Loop * Orchestrator-Workers * "
        "Evaluator-Optimizer * Shared Memory * Adversarial Agents[/dim]\n"
    )


if __name__ == "__main__":
    print_banner()
