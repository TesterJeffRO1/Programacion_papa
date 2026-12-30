import os
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from pathlib import Path
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError

PORTAL_URL = os.environ["PORTAL_URL"]
PORTAL_USER = os.environ["PORTAL_USER"]
PORTAL_PASS = os.environ["PORTAL_PASS"]

EMAIL_FROM = os.environ["EMAIL_FROM"]
EMAIL_APP_PASS = os.environ["EMAIL_APP_PASS"]
EMAIL_TO = os.environ["EMAIL_TO"]

BOGOTA_TZ = timezone(timedelta(hours=-5))


def cerrar_noticias(page) -> None:
    """Cierra la ventana emergente de Noticias si aparece."""
    page.wait_for_timeout(1500)
    selectores_cerrar = [
        '.modal.show button.close',
        '.modal.in button.close',
        'button[aria-label="Close"]',
        'button.close:visible',
        'button:has-text("×"):visible',
        '.close:visible',
    ]
    for sel in selectores_cerrar:
        try:
            boton = page.locator(sel).first
            if boton.is_visible(timeout=1500):
                boton.click()
                page.wait_for_timeout(800)
                return
        except Exception:
            continue

    # Respaldo con la tecla Escape si el modal sigue visible
    try:
        if page.locator('text=Nuevas noticias').first.is_visible(timeout=1000):
            page.keyboard.press("Escape")
            page.wait_for_timeout(800)
    except Exception:
        pass


def descargar_pdf() -> Path:
    destino = Path("programacion.pdf")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            accept_downloads=True,
            viewport={"width": 1366, "height": 900},
        )
        # Evita que window.print() congele al robot en el navegador invisible
        context.add_init_script("window.print = () => {};")

        page = context.new_page()

        # 1. Entrar al login e iniciar sesión
        page.goto(PORTAL_URL, wait_until="networkidle", timeout=60000)
        page.locator('input[placeholder*="Usuario" i], input[type="text"]').first.fill(PORTAL_USER)
        page.locator('input[placeholder*="Contraseña" i], input[type="password"]').first.fill(PORTAL_PASS)
        page.locator('button:has-text("Iniciar sesión"), input[value*="Iniciar" i], input[type="submit"]').first.click()
        page.wait_for_load_state("networkidle", timeout=60000)

        # 2. Cerrar modal de Noticias (primera vez)
        cerrar_noticias(page)

        # 3. Hacer clic en "Tirilla"
        page.locator('text=Tirilla').first.click()
        page.wait_for_load_state("networkidle", timeout=60000)

        # 4. Cerrar modal de Noticias (segunda vez)
        cerrar_noticias(page)

        # 5. Hacer clic en "CONSULTAR"
        page.locator('button:has-text("CONSULTAR"), a:has-text("CONSULTAR"), input[value*="CONSULTAR" i]').first.click()
        page.wait_for_load_state("networkidle", timeout=60000)
        page.wait_for_timeout(2500)

        # 6. Hacer clic en "IMPRIMIR" y guardar la ventana de impresión como PDF
        guardado = False
        try:
            with context.expect_page(timeout=15000) as popup_info:
                page.locator('button:has-text("IMPRIMIR"), a:has-text("IMPRIMIR"), input[value*="IMPRIMIR" i]').first.click()
            popup = popup_info.value
            popup.wait_for_load_state("load", timeout=30000)
            popup.wait_for_timeout(1500)
            popup.pdf(
                path=str(destino),
                format="Letter",
                print_background=True,
                margin={"top": "10mm", "bottom": "10mm", "left": "10mm", "right": "10mm"},
            )
            guardado = True
        except PlaywrightTimeoutError:
            pass

        # Respaldo: si IMPRIMIR no abrió una ventana nueva, usar "Exportar a PDF"
        if not guardado:
            with page.expect_download(timeout=30000) as download_info:
                page.locator('text=Exportar a PDF').first.click()
            download = download_info.value
            download.save_as(destino)

        browser.close()

    if not destino.exists() or destino.stat().st_size == 0:
        raise RuntimeError("No se pudo generar el archivo programacion.pdf")

    return destino


def enviar_correo(archivo_pdf: Path) -> None:
    ahora = datetime.now(BOGOTA_TZ)
    fecha = ahora.strftime("%Y-%m-%d")
    tipo = "Fin de semana" if ahora.weekday() == 4 else "Semana"

    msg = EmailMessage()
    msg["Subject"] = f"Programación {tipo} ({fecha})"
    msg["From"] = EMAIL_FROM
    msg["To"] = EMAIL_TO
    msg.set_content(f"Hola,\n\nAdjunto la programación correspondiente a {tipo.lower()} ({fecha}).")

    msg.add_attachment(
        archivo_pdf.read_bytes(),
        maintype="application",
        subtype="pdf",
        filename=f"programacion_{fecha}.pdf",
    )

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
        smtp.login(EMAIL_FROM, EMAIL_APP_PASS)
        smtp.send_message(msg)


if __name__ == "__main__":
    pdf = descargar_pdf()
    enviar_correo(pdf)
    print("PDF generado y enviado correctamente.")
