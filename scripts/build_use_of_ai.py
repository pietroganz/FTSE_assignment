"""Compile the standalone AI disclosure from any working directory."""
from pathlib import Path
import subprocess
import tempfile


def main():
    paper = Path(__file__).resolve().parents[1] / "paper"
    with tempfile.TemporaryDirectory() as output:
        subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-halt-on-error",
             "-jobname=Ganzerli_Menci_Tisci_Use_of_AI",
             f"-output-directory={output}", "use_of_ai.tex"],
            cwd=paper, check=True,
        )
        pdf = Path(output) / "Ganzerli_Menci_Tisci_Use_of_AI.pdf"
        (paper / pdf.name).write_bytes(pdf.read_bytes())


if __name__ == "__main__":
    main()
