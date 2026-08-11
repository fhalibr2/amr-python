import time
import logging
import threading
import psutil
import pyautogui
import pytesseract
from PIL import ImageGrab
from flask import Flask, request, jsonify

# ================= CONFIGURAÇÕES =================
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Coordenadas (ajuste conforme sua tela 1920x1080)
POS_ATALHO = (119, 234)          # Atalho do Emissor na área de trabalho
POS_USUARIO = (779, 332)         # Campo usuário no login
POS_SENHA = (812, 366)           # Campo senha no login
POS_OK = (778, 414)              # Botão OK no login
POS_CODIGO = (308, 149)          # Campo código na janela principal
POS_DESCER_PRODUTO = (1306, 379) # Clique para descer (ou confirmar)
POS_ESTOQUE = (955, 445)         # Centro da região do estoque (OCR)
POS_FECHAR1 = (148, 450)         # Primeiro clique para fechar
POS_FECHAR2 = (235, 660)         # Segundo clique para fechar
POS_FECHAR3 = (738, 451)         # Terceiro clique para fechar
POS_FECHAR_TUDO = (1350, 7)      # Botão fechar da janela

# Região para OCR - garantindo coordenadas válidas
OFFSET_X = 40  # metade da largura (80)
OFFSET_Y = 15  # metade da altura (30)
left = POS_ESTOQUE[0] - OFFSET_X
top = POS_ESTOQUE[1] - OFFSET_Y
right = POS_ESTOQUE[0] + OFFSET_X
bottom = POS_ESTOQUE[1] + OFFSET_Y
OCR_REGION = (left, top, right, bottom)  # left, top, right, bottom

gui_lock = threading.Lock()
app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.3

# ================= FUNÇÕES DE CONTROLE =================

def kill_emissor():
    for proc in psutil.process_iter(['name', 'pid']):
        if proc.info['name'] and proc.info['name'].lower() == "emissor.exe":
            try:
                proc.kill()
                logging.info(f"Processo Emissor.exe (PID {proc.info['pid']}) finalizado.")
            except Exception as e:
                logging.error(f"Erro ao matar processo: {e}")
    time.sleep(1)

def is_process_running():
    for proc in psutil.process_iter(['name']):
        if proc.info['name'] and proc.info['name'].lower() == "emissor.exe":
            return True
    return False

def ir_para_area_trabalho():
    logging.info("Navegando para a Área de Trabalho...")
    pyautogui.hotkey('win', 'd')
    time.sleep(0.5)

def abrir_emissor():
    logging.info("Dando duplo clique no atalho do Emissor...")
    pyautogui.doubleClick(POS_ATALHO)
    time.sleep(3)

def esperar_janela_login():
    timeout = 10
    start = time.time()
    while time.time() - start < timeout:
        try:
            pyautogui.click(POS_USUARIO)
            time.sleep(0.2)
            return True
        except:
            time.sleep(0.5)
    return False

def realizar_login():
    logging.info("Realizando login...")
    if not esperar_janela_login():
        logging.warning("Janela de login não detectada, tentando mesmo assim...")
    pyautogui.click(POS_USUARIO)
    time.sleep(0.3)
    pyautogui.write("Sortee")
    pyautogui.click(POS_SENHA)
    time.sleep(0.3)
    pyautogui.write("Sortee")
    pyautogui.click(POS_OK)
    time.sleep(2)

def consultar_estoque(ean):
    """Insere o EAN, pesquisa e retorna o estoque (int). Retorna 0 se não encontrar."""
    pyautogui.click(POS_CODIGO)
    time.sleep(0.3)
    pyautogui.hotkey('ctrl', 'a')
    pyautogui.press('delete')
    pyautogui.write(ean)
    pyautogui.press('enter')
    time.sleep(1.5)

    pyautogui.click(POS_DESCER_PRODUTO)
    time.sleep(0.5)

    # Captura a região do estoque com segurança
    try:
        left, top, right, bottom = OCR_REGION
        if left >= right or top >= bottom:
            logging.error("Região OCR inválida: left>=right ou top>=bottom")
            return 0
        screenshot = ImageGrab.grab(bbox=(left, top, right, bottom))
        gray = screenshot.convert('L')
        threshold = 200
        gray = gray.point(lambda p: p > threshold and 255)
        texto = pytesseract.image_to_string(gray, config='--psm 8 -c tessedit_char_whitelist=0123456789')
        texto = texto.strip()
        logging.info(f"OCR extraiu: '{texto}'")
        if not texto:
            return 0  # Estoque zerado ou não encontrado
        return int(texto)
    except Exception as e:
        logging.error(f"Erro na captura OCR: {e}")
        return 0

def fechar_emissor():
    logging.info("Fechando Emissor...")
    pyautogui.click(POS_FECHAR1)
    time.sleep(0.2)
    pyautogui.click(POS_FECHAR2)
    time.sleep(0.2)
    pyautogui.click(POS_FECHAR3)
    time.sleep(0.2)
    pyautogui.click(POS_FECHAR_TUDO)
    time.sleep(0.5)

# ================= ENDPOINT =================

@app.route('/estoque', methods=['GET'])
def get_stock():
    ean = request.args.get('ean')
    if not ean:
        return jsonify({"error": "Parâmetro 'ean' é obrigatório"}), 400

    with gui_lock:
        max_retries = 3
        for attempt in range(max_retries):
            try:
                logging.info(f"Tentativa {attempt+1} para EAN {ean}")

                if not is_process_running():
                    ir_para_area_trabalho()
                    abrir_emissor()
                    realizar_login()
                else:
                    logging.info("Emissor já está rodando. Reiniciando...")
                    fechar_emissor()
                    kill_emissor()
                    ir_para_area_trabalho()
                    abrir_emissor()
                    realizar_login()

                estoque = consultar_estoque(ean)
                fechar_emissor()
                return jsonify({"ean": ean, "estoque": estoque})

            except Exception as e:
                logging.error(f"Erro na tentativa {attempt+1}: {e}")
                try:
                    fechar_emissor()
                except:
                    pass
                kill_emissor()
                time.sleep(2)
                if attempt == max_retries - 1:
                    return jsonify({"error": f"Falha após {max_retries} tentativas: {str(e)}"}), 500

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)