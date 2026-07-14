from rich.console import Console
from rich.traceback import install
from datetime import datetime

install()
console = Console()


def _timestamp():
    return datetime.now().strftime("%H:%M:%S")


def error(msg: str):
    console.print(f"[bold red]ERROR[/bold red] [dim]{_timestamp()}[/dim]  {msg}")


def warning(msg: str):
    console.print(f"[bold yellow]WARN [/bold yellow] [dim]{_timestamp()}[/dim]  {msg}")


def success(msg: str):
    console.print(f"[bold green]OK   [/bold green] [dim]{_timestamp()}[/dim]  {msg}")


def info(msg: str):
    console.print(f"[bold cyan]INFO [/bold cyan] [dim]{_timestamp()}[/dim]  {msg}")


def debug(msg: str):
    console.print(f"[dim magenta]DEBUG  {_timestamp()}  {msg}[/dim magenta]")