"""Конвертер percent-скриптів (# %% / # %% [markdown]) у .ipynb."""
import sys, re, nbformat
def convert(src, dst):
    text = open(src, encoding="utf-8").read()
    cells = []
    for chunk in re.split(r"^# %%", text, flags=re.M)[1:]:
        head, _, body = chunk.partition("\n")
        body = body.strip("\n")
        if "[markdown]" in head:
            md = "\n".join(l[2:] if l.startswith("# ") else l.lstrip("#") for l in body.splitlines())
            cells.append(nbformat.v4.new_markdown_cell(md))
        else:
            cells.append(nbformat.v4.new_code_cell(body))
    nb = nbformat.v4.new_notebook(cells=cells)
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    nbformat.write(nb, dst)
if __name__ == "__main__":
    for f in sys.argv[1:]: convert(f, f[:-3] + ".ipynb")
