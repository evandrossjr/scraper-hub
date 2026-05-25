from flask import Flask, render_template, request, redirect, url_for, session, jsonify
import requests
import os
import zipfile
import io
from PIL import Image
from functools import wraps
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "troque-essa-chave-em-producao")

USUARIO = os.environ.get("APP_USER")
SENHA   = os.environ.get("APP_PASS")
N8N_WEBHOOK_URL = os.environ.get("N8N_WEBHOOK_URL")

if not all([USUARIO, SENHA, N8N_WEBHOOK_URL]):
    raise RuntimeError("Variáveis de ambiente APP_USER, APP_PASS e N8N_WEBHOOK_URL são obrigatórias.")

historico = []

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get("logado"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated

@app.route("/", methods=["GET"])
@login_required
def index():
    return render_template("index.html", historico=historico)

@app.route("/login", methods=["GET", "POST"])
def login():
    erro = None
    if request.method == "POST":
        if request.form["usuario"] == USUARIO and request.form["senha"] == SENHA:
            session["logado"] = True
            return redirect(url_for("index"))
        erro = "Usuário ou senha incorretos."
    return render_template("login.html", erro=erro)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/enviar", methods=["POST"])
@login_required
def enviar():
    url = request.form.get("url", "").strip()
    if not url:
        return jsonify({"ok": False, "msg": "URL não pode ser vazia."}), 400

    payload = {"Link do Produto": url}

    try:
        resp = requests.post(N8N_WEBHOOK_URL, json=payload, timeout=120)
        resp.raise_for_status()
        dados = resp.json()

        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr(f"{dados['nome']}_descricao.txt", dados['descricao'])

            for i, foto_url in enumerate(dados.get('fotos', []), 1):
                try:
                    r = requests.get(foto_url, timeout=15)
                    r.raise_for_status()

                    img_raw = Image.open(io.BytesIO(r.content))
                    fundo = Image.new('RGB', (1200, 1200), (255, 255, 255))

                    if img_raw.mode in ('RGBA', 'LA', 'P'):
                        img_rgba = img_raw.convert('RGBA')
                        img_rgba.thumbnail((1200, 1200), Image.LANCZOS)
                        offset = ((1200 - img_rgba.width) // 2, (1200 - img_rgba.height) // 2)
                        fundo.paste(img_rgba, offset, mask=img_rgba.split()[3])
                    else:
                        img_rgb = img_raw.convert('RGB')
                        img_rgb.thumbnail((1200, 1200), Image.LANCZOS)
                        offset = ((1200 - img_rgb.width) // 2, (1200 - img_rgb.height) // 2)
                        fundo.paste(img_rgb, offset)

                    out = io.BytesIO()
                    fundo.save(out, format='JPEG', quality=90)
                    zf.writestr(f"{dados['nome']}_foto_{i}.jpg", out.getvalue())

                except Exception as e:
                    print(f"Erro foto {i}: {e}")
                    continue

        zip_buffer.seek(0)

        historico.insert(0, {
            "url":    url,
            "hora":   datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            "status": "sucesso",
            "msg":    "ZIP gerado com sucesso.",
        })

        return zip_buffer.read(), 200, {
            "Content-Type": "application/zip",
            "Content-Disposition": f"attachment; filename={dados['nome']}.zip"
        }

    except requests.exceptions.RequestException as e:
        historico.insert(0, {
            "url":    url,
            "hora":   datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
            "status": "erro",
            "msg":    "Erro ao processar a requisição.",
        })
        app.logger.error(f"Erro ao chamar n8n: {e}")
        return jsonify({"ok": False, "msg": "Erro ao processar a requisição."}), 500

if __name__ == "__main__":
    app.run(debug=True, port=5000)