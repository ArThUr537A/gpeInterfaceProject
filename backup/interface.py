import tkinter as tk
from tkinter import filedialog, messagebox
import subprocess
import sys
import os


class Aplicativo(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Análise GPE")
        self.geometry("320x270")
        self.resizable(False, False)

        self.pasta_selecionada = ""

        # Frame principal
        self.frame = tk.Frame(
            self,
            padx=10,
            pady=10
        )
        self.frame.place(x=12, y=12, width=284, height=258)

        # Botão Select Folder
        self.btn_pasta = tk.Button(
            self.frame,
            text="Select Folder",
            width=12,
            command=self.selecionar_pasta
        )
        self.btn_pasta.place(x=0, y=0)

        # Label Area
        self.label_area = tk.Label(
            self.frame,
            text="Area (cm²)"
        )
        self.label_area.place(x=0, y=38)

        # Caixa de entrada Area
        self.entry_area = tk.Entry(
            self.frame,
            width=13,
            font=("Arial", 11)
        )
        self.entry_area.place(x=0, y=60, height=25)

        # Botão Add
        self.btn_add = tk.Button(
            self.frame,
            text="Add",
            width=7,
            command=self.adicionar
        )
        self.btn_add.place(x=126, y=60)

        # Informações da pasta
        self.label_folder = tk.Label(
            self.frame,
            text="Folder:"
        )
        self.label_folder.place(x=0, y=112)

        # Informações da área
        self.label_area_info = tk.Label(
            self.frame,
            text="Area:"
        )
        self.label_area_info.place(x=0, y=137)

        # Botão Analyze
        self.btn_analyze = tk.Button(
            self.frame,
            text="Analyze",
            width=12,
            command=self.analisar
        )
        self.btn_analyze.place(x=0, y=174)

    def selecionar_pasta(self):
        pasta = filedialog.askdirectory()

        if pasta:
            self.pasta_selecionada = pasta
            self.label_folder.config(
                text=f"Folder: {pasta}"
            )

    def adicionar(self):
        area = self.entry_area.get()

        if area:
            self.label_area_info.config(
                text=f"Area: {area} cm²"
            )

    def analisar(self):
        pasta = self.pasta_selecionada
        area = self.entry_area.get()

        # Verificar se os campos foram preenchidos
        if not pasta:
            messagebox.showwarning(
                "Aviso",
                "Selecione uma pasta."
            )
            return

        if not area:
            messagebox.showwarning(
                "Aviso",
                "Digite o valor da área."
            )
            return

        try:
            area = float(area.replace(",", "."))

        except ValueError:
            messagebox.showerror(
                "Erro",
                "Digite um valor numérico válido para a área."
            )
            return

        # Localizar main.py na mesma pasta da interface
        caminho_script = os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "main.py"
        )

        try:
            subprocess.run(
                [sys.executable, caminho_script, pasta, str(area)],
                check=True
            )

        except subprocess.CalledProcessError as erro:
            messagebox.showerror(
                "Erro",
                f"O script apresentou um erro:\n{erro}"
            )


if __name__ == "__main__":
    app = Aplicativo()
    print("Essa")
    app.mainloop()
