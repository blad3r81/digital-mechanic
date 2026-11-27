import os
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env')
DATA = ROOT / 'data'
DATA.mkdir(exist_ok=True)
DB_PATH = Path(os.getenv('DATABASE_PATH', str(DATA / 'mechanic.sqlite')))
MANUALS_DIR = Path(os.getenv('MANUALS_DIR', str(DATA / 'manuals')))
ML_URL = os.getenv('MOCK_ML_URL', 'http://127.0.0.1:8001').rstrip('/')
TOIR_URL = os.getenv('MOCK_TOIR_URL', 'http://127.0.0.1:8002').rstrip('/')
VEHICLES_PATH = Path(os.getenv('VEHICLES_PATH', str(ROOT / 'vendor/organizer_mock/data/vehicles.json')))

MANUALS = [
 {'id':'yamz236-re','file':'ЯМЗ_236_руководство по эксплуатации.pdf','title':'236-3902150-Б РЭ (2010)','engines':['ЯМЗ-236М2']},
 {'id':'yamz236-rk','file':'ЯМЗ_236_руководство по РЕМОНТУ.pdf','title':'236.01.01 РК (2014)','engines':['ЯМЗ-236М2']},
 {'id':'yamz536-re','file':'yamz-536_re_2016.pdf','title':'536.3902150 РЭ (2016)','engines':['ЯМЗ-536']},
 {'id':'yamz536-rk','file':'yamz-536_rk_2013.pdf','title':'536.01.02 РК (2013)','engines':['ЯМЗ-536']},
 {'id':'zmz5234-rk','file':'zmz-5234_rk_2025.pdf','title':'Двигатели ЗМЗ-5234.10 со сцеплением. Руководство по ремонту (2025)','engines':['ЗМЗ-5234.10']},
 {'id':'zmz409-rk','file':'zmz-40904-40905_rk_2025.pdf','title':'ЗМЗ-40904.10 и ЗМЗ-40905.10. Руководство по эксплуатации, ТО и ремонту (2025)','engines':['ЗМЗ-40904.10','ЗМЗ-40905.10']},
]
