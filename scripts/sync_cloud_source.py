"""Mirror deployable source (never its Git credentials or runtime objects) into public repo."""
from pathlib import Path
import shutil
ROOT=Path(__file__).resolve().parents[1]
for name in ('worker','drizzle','tests','.openai'):
    source=ROOT/'cloud'/name;dest=ROOT/'deploy'/name
    shutil.copytree(source,dest,dirs_exist_ok=True)
for name in ('package.json','build.mjs','.gitignore'):shutil.copyfile(ROOT/'cloud'/name,ROOT/'deploy'/name)
print('Cloud source mirrored without credentials or private documents.')
