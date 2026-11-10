import smtplib

host = "sandbox.smtp.mailtrap.io"
port = 587
username = "YOUR_USERNAME"
password = "YOUR_PASSWORD"

try:
    print("Connecting...")
    server = smtplib.SMTP(host, port, timeout=10)
    print("Connected")

    server.starttls()
    print("STARTTLS OK")

    server.login(username, password)
    print("Login OK")

    server.quit()
    print("SUCCESS")

except Exception as e:
    print("ERROR:", repr(e))
