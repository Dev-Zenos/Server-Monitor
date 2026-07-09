import json
import os
import subprocess
import time
import signal
import sys
import threading
import uuid

from contextlib import contextmanager
from rich import print
from rich.console import Console
from rich.panel import Panel

console = Console()
stop_event = threading.Event()

MAIN_CONFIG = "main_config.json"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

os.makedirs(os.path.join(SCRIPT_DIR, "Cache"), exist_ok=True)


class RepositoryObserver:
    def __init__(self, observerId, repoPath, serviceName, codingEnvironment, frequency=60, commandPrefix=""):
        self.repoPath = repoPath
        self.serviceName = serviceName
        self.checkFrequency = frequency
        self.codeEnvironment = codingEnvironment
        self.commandPrefix = commandPrefix.split()
        if not self.codeEnvironment:
            raise ValueError("No code environment provided")
        self.observerId = observerId
        if not self.observerId:
            raise ValueError("No observer ID provided")

        self.pullCommand = self.commandPrefix + ["git", "pull"]
        if self.codeEnvironment not in ("python", "nodejs"):
            raise ValueError("Unsupported code environment")

    def pull(self):
        results = subprocess.run(
            self.pullCommand, 
            cwd=self.repoPath, 
                capture_output=True, 
                text=True
            )
        console.log({f"{self.observerId}": results.stdout}, log_locals=True)
        if results.returncode != 0:
            console.print(Panel(f" Error occurred while pulling from repository: {results.stderr} ", title="Error Alert", border_style="red"))
            return {"success": False, "message": f"{results.stderr}"}
        return {"success": True, "message": f"{results.stdout}"}

    def package_installation(self, pull_results):
        if self.codeEnvironment == "python":
            requirementsPath = os.path.join(SCRIPT_DIR, "Cache", f"requirements_{self.observerId}.txt")
            installPackages = not os.path.exists(requirementsPath)
            pipFreezeCmdParam = self.commandPrefix + ["pipreqs", "--savepath", requirementsPath]
            if installPackages:
                pipFreezeCmd = subprocess.run(
                    pipFreezeCmdParam,
                    cwd=self.repoPath,
                    capture_output=True,
                    text=True
                )
            else:
                with open(requirementsPath, "r") as f:
                    requirements_old = f.readlines()
                pipFreezeCmd = subprocess.run(
                    pipFreezeCmdParam,
                    cwd=self.repoPath,
                    capture_output=True,
                    text=True
                )
            console.log({f"{self.observerId}": pipFreezeCmd.stdout}, log_locals=True)
            if pipFreezeCmd.returncode != 0:
                console.print(Panel(f" Error occurred while installing packages: {pipFreezeCmd.stderr} ", title="Error Alert", border_style="red"))
                return {"success": False, "message": f"{pipFreezeCmd.stderr}"}
            if not installPackages:
                with open(requirementsPath, "r") as f:
                    requirements_new = f.readlines()
                    if requirements_old != requirements_new:
                        console.log({f"{self.observerId}": "New requirements detected."}, log_locals=True)
                        installPackages = True
            
            if installPackages:
                pipInstallCmdParam = self.commandPrefix + ["pip", "install", "-r", requirementsPath]
                pipInstallCmd = subprocess.run(
                    pipInstallCmdParam,
                    cwd=self.repoPath,
                    capture_output=True,
                    text=True
                )
                console.log({f"{self.observerId}": pipInstallCmd.stdout}, log_locals=True)
                if pipInstallCmd.returncode != 0:
                    console.print(Panel(f" Error occurred while installing packages: {pipInstallCmd.stderr} ", title="Error Alert", border_style="red"))
                    return {"success": False, "message": f"{pipInstallCmd.stderr}"}
                return {"success": True, "message": "Packages installed successfully."}
            else:
                return {"success": True, "message": "No new packages to install."}
        elif self.codeEnvironment == "nodejs":
            nodeModulesPath = os.path.join(self.repoPath, f"node_modules")
            installPackages = not os.path.exists(nodeModulesPath)
            if not installPackages:
                installPackages = "package.json" in pull_results or "package-lock.json" in pull_results
            if installPackages:
                npmInstallCmdParam = self.commandPrefix + ["npm", "install"]
                npmInstallCmd = subprocess.run(
                    npmInstallCmdParam,
                    cwd=self.repoPath,
                    capture_output=True,
                    text=True
                )
                console.log({f"{self.observerId}": npmInstallCmd.stdout}, log_locals=True)
                if npmInstallCmd.returncode != 0:
                    console.print(Panel(f" Error occurred while installing packages: {npmInstallCmd.stderr} ", title="Error Alert", border_style="red"))
                    return {"success": False, "message": f"{npmInstallCmd.stderr}"}
                return {"success": True, "message": "Packages installed successfully."}
            else:
                return {"success": True, "message": "No new packages to install."}

    def restartService(self):
        restartCmd = subprocess.run(
            ["sudo", "systemctl", "restart", self.serviceName],
            capture_output=True,
            text=True
        )
        
        if restartCmd.returncode != 0:
            console.print(Panel(f" Error occurred while restarting service: {restartCmd.stderr} ", title="Error Alert", border_style="red"))
        else:
            print(f"Service '{self.serviceName}' restarted successfully.")

    def run(self, stop_event=None):
        console.print(Panel(
            f"Starting observer '{self.observerId}' — checking every {self.checkFrequency}s",
            border_style="green"
        ))
        self.next_run = time.monotonic()
        while stop_event is None or not stop_event.is_set():
            try:
                self.last_run = time.time()
                pull_result = self.pull()
 
                if pull_result["success"]:
                    install_result = self.package_installation(pull_result["message"])
                    if not install_result["success"]:
                        console.print(Panel(
                            f"Package installation failed: {install_result['message']}",
                            title="Error Alert", border_style="red"
                        ))
                    else:
                        if not "up to date." in pull_result["message"]:
                            self.restartService()
                else:
                    console.print(Panel(
                        f"Pull failed, skipping package installation: {pull_result['message']}",
                        title="Error Alert", border_style="yellow"
                    ))
 
            except Exception as e:
                # Never let one bad cycle kill the whole observer loop
                console.print(Panel(f"Unexpected error in observer loop: {e}", title="Error Alert", border_style="red"))
 
            self.next_run += self.checkFrequency
            sleep_for = max(0, self.next_run - time.monotonic())
            if stop_event is not None:
                stop_event.wait(timeout=sleep_for)
            else:
                time.sleep(sleep_for)
 
 
def _run_observer(observer: RepositoryObserver):
    """Wrap observer.run() so it can be stopped via stop_event."""
    console.print(Panel(f"Thread started for observer '{observer.observerId}'", border_style="cyan"))
    try:
        observer.run(stop_event=stop_event)
    except Exception as e:
        console.print(Panel(f"Observer '{observer.observerId}' crashed: {e}", title="Error Alert", border_style="red"))
 
 
def load_observers() -> list[RepositoryObserver]:
    with open(MAIN_CONFIG, "r") as f:
        main_config = json.load(f)
 
    entries = main_config.get("observers", [])
    if not entries:
        raise ValueError(f"No 'observers' list found in {MAIN_CONFIG}")
 
    seen_ids = set()
    seen_paths = set()
    observers = []
 
    for entry in entries:
        observerId = entry.get("observerId")
        repoPath = entry.get("repoPath")
 
        if observerId in seen_ids:
            raise ValueError(f"Duplicate observerId in config: '{observerId}'")
        if repoPath in seen_paths:
            raise ValueError(
                f"Multiple observers point at the same repoPath ('{repoPath}'). "
                "Running git pull / package installs concurrently in the same "
                "directory will cause lock/race errors — give each observer its own repoPath."
            )
        seen_ids.add(observerId)
        seen_paths.add(repoPath)
 
        observers.append(RepositoryObserver(observerId=observerId, repoPath=repoPath, serviceName=entry.get("serviceName"), codingEnvironment=entry.get("codeEnvironment"), frequency=entry.get("checkFrequency", 60), commandPrefix=entry.get("commandPrefix", "")))
 
    return observers
 
 
def main():
    observers = load_observers()
 
    threads = []
    for obs in observers:
        t = threading.Thread(target=_run_observer, args=(obs,), name=obs.observerId, daemon=True)
        t.start()
        threads.append(t)
 
    def _handle_shutdown(signum, frame):
        console.print(Panel("Shutdown signal received, stopping observers...", border_style="yellow"))
        stop_event.set()
 
    signal.signal(signal.SIGINT, _handle_shutdown)
    signal.signal(signal.SIGTERM, _handle_shutdown)
 
    # Keep the main thread alive until stop_event is set, then join workers.
    while not stop_event.is_set():
        stop_event.wait(timeout=1)
 
    for t in threads:
        t.join(timeout=10)
 
    console.print(Panel("All observers stopped.", border_style="green"))
 

def cli():

    # If first arg is false, skip cli
    print(sys.argv)
    if len(sys.argv) > 1 and sys.argv[1].lower() == 'false':
        print("[green]Skipping CLI setup.[/green]")
        main()
        return

    print("[bold cyan]\n\n ----[ Repository Observer ] ---- \n\n[/bold cyan]")
    print("[yellow]Please enter the repository path:[/yellow]")
    repoPath = input().strip()

    while not os.path.isdir(repoPath):
        print("[red]\nInvalid repository path\n.[/red]")
        print("[yellow]Please enter the repository path:[/yellow]")
        repoPath = input().strip()

    print("[yellow]Please enter the service name:[/yellow]")
    serviceName = input().strip()
    while not serviceName:
        print("[red]\nInvalid service name. Please enter a valid name.\n.[/red]")
        print("[yellow]Please enter the service name:[/yellow]")
        serviceName = input().strip()

    print("[yellow]Please enter the frequency (in seconds, default 60):[/yellow]")
    frequency = input().strip()
    if not frequency:
        frequency = "60"
    while not frequency.isdigit():
        print("[red]\nInvalid frequency. Please enter a number.\n.[/red]")
        print("[yellow]Please enter the frequency (in seconds):[/yellow]")
        frequency = input().strip()
    frequency = int(frequency)

    print("[yellow] Any command prefixes needed? (Example: sudo -u www-data) [/yellow]")
    commandPrefix = input().strip()
    if not commandPrefix:
        commandPrefix = ""

    print("[yellow] Please provide the coding environment (python or nodejs):[/yellow]")
    codingEnvironment = input().strip()
    while codingEnvironment not in ["python", "nodejs"]:
        print("[red]\nInvalid coding environment. Please enter 'python' or 'nodejs'.\n.[/red]")
        print("[yellow]Please enter the coding environment (python or nodejs):[/yellow]")
        codingEnvironment = input().strip()

    observerId = uuid.uuid4().hex
    with open(MAIN_CONFIG, "r") as f:
        config = json.load(f)
    if not config:
        config = { "observers": [] }
    config["observers"].append({
        "observerId": observerId,
        "repoPath": repoPath,
        "serviceName": serviceName,
        "checkFrequency": frequency,
        "commandPrefix": commandPrefix,
        "codeEnvironment": codingEnvironment
    })

    with open(MAIN_CONFIG, "w") as f:
        json.dump(config, f)

    print("[green]\nConfiguration complete. \n\n[/green]")
    print("[blue]┌─ Observer Details ──────────────────────────[/blue]")
    print(f"[blue]│ Observer ID: {observerId} [/blue]")
    print(f"[blue]│ Repository Path: {repoPath} [/blue]")
    print(f"[blue]│ Frequency: {frequency} seconds [/blue]")
    print(f"[blue]│ Command Prefix: {commandPrefix} [/blue]")
    print(f"[blue]│ Coding Environment: {codingEnvironment} [/blue]")
    print("[blue]└─────────────────────────────────────────────[/blue]")

    print("\n\n\n")
    print("[green] Starting observers...[/green]")
    main()

if __name__ == "__main__":
    cli()