"""Script para executar o dashboard automaticamente."""

from flask_arbitrage_dashboard import app

if __name__ == "__main__":
    print("Iniciando dashboard em http://localhost:5000")
    app.run(debug=False, host='0.0.0.0', port=5000)