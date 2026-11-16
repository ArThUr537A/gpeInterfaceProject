import tkinter as tk
from tkinter import filedialog


class App(tk.Tk):
    def __init__(self):
        super().__init__()

        self.title("Análise GPE")
        self.geometry("400x100")

        self.label = tk.Label(self, text="No folder selected")
        self.label.pack(pady=10)
        self.folderDirectory = ""

        self.buttonDir = tk.Button(self,
                                   text="Select folder",
                                   command=self.DirectorySelect
                                   )
        self.buttonDir.pack(side="left", padx=25)

        self.frameInput = tk.Frame(self)
        self.frameInput.pack(side="left", padx=5)

        self.labelInput = tk.Label(self.frameInput, text=" Area (cm²):")
        self.labelInput.pack(side="top")

        self.inputNumber = tk.Entry(self.frameInput, width=8)
        self.inputNumber.pack(side="top")

        self.buttonRun = tk.Button(self,
                                   text="Analyze",
                                   command=self.RunScript
                                   )
        self.buttonRun.pack(side="right", padx=25)

        self.labeldown = tk.Label(self, text="")
        self.labeldown.pack(side="bottom", pady=5)

    def DirectorySelect(self):
        directory = filedialog.askdirectory(title="Select folder")
        if directory:
            self.folderDirectory = directory
            self.label.config(text=directory)
            print("Selected folder", directory)


    def RunScript(self):
        self.labeldown.config(text= "Success!")
        pass
app = App()
app.mainloop()