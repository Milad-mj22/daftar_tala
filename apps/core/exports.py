from base64 import b64encode
from datetime import date
from decimal import Decimal
from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from django.conf import settings
from django.core.files.storage import default_storage
from django.http import HttpResponse
from django.shortcuts import render
from django.template.loader import render_to_string
import jdatetime

from .money import Money, decimal_text, grouped_money

MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def spreadsheet(values):
    sheet = ET.Element("worksheet", xmlns=MAIN_NS)
    views = ET.SubElement(sheet, "sheetViews")
    ET.SubElement(views, "sheetView", rightToLeft="1", workbookViewId="0")
    ET.SubElement(sheet, "sheetFormatPr", defaultRowHeight="13.5")
    if values and values[0]:
        columns = ET.SubElement(sheet, "cols")
        for index, title in enumerate(values[0], 1):
            # Width is measured against the workbook font's digit width, with space for Persian headings.
            width = max(10, min(255, len(str(title)) * 1.3 + 5))
            ET.SubElement(columns, "col", min=str(index), max=str(index), width=f"{width:.1f}", customWidth="1")
    data = ET.SubElement(sheet, "sheetData")
    for row_index, values_row in enumerate(values, 1):
        row = ET.SubElement(data, "row", r=str(row_index))
        if row_index == 1:
            row.set("ht", "16")
            row.set("customHeight", "1")
        for value in values_row:
            is_money = isinstance(value, Money)
            if is_money:
                value = value.value
            if isinstance(value, date):
                value = jdatetime.date.fromgregorian(date=value).strftime("%Y/%m/%d")
            number = decimal_text(value) if isinstance(value, (int, Decimal)) else None
            numeric = number is not None and len(number.replace("-", "").replace(".", "").lstrip("0")) <= 15
            cell = ET.SubElement(row, "c", t="n" if numeric else "inlineStr")
            if row_index == 1:
                cell.set("s", "3")
            if numeric:
                if is_money and row_index != 1:
                    cell.set("s", "2" if "." in number else "1")
                ET.SubElement(cell, "v").text = number
            else:
                if is_money and value is not None:
                    value = grouped_money(value)
                text_node = ET.SubElement(ET.SubElement(cell, "is"), "t", {"xml:space": "preserve"})
                text_node.text = "" if value is None else "".join(ch for ch in str(value)
                    if ch in "\t\n\r" or 32 <= ord(ch) <= 0xD7FF or 0xE000 <= ord(ch) <= 0xFFFD or ord(ch) >= 0x10000)
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>')
        for path, target, type_name in [("_rels/.rels", "xl/workbook.xml", "officeDocument"),
                                        ("xl/_rels/workbook.xml.rels", "worksheets/sheet1.xml", "worksheet")]:
            styles = f'<Relationship Id="rId2" Type="{REL_NS}/styles" Target="styles.xml"/>' if type_name == "worksheet" else ""
            archive.writestr(path, '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                             f'<Relationship Id="rId1" Type="{REL_NS}/{type_name}" Target="{target}"/>{styles}</Relationships>')
        archive.writestr("xl/workbook.xml", f'<workbook xmlns="{MAIN_NS}" xmlns:r="{REL_NS}">'
                         '<bookViews><workbookView/></bookViews>'
                         '<sheets><sheet name="گزارش" sheetId="1" r:id="rId1"/></sheets></workbook>')
        archive.writestr("xl/worksheets/sheet1.xml", ET.tostring(sheet, encoding="utf-8"))
        archive.writestr("xl/styles.xml", f'<styleSheet xmlns="{MAIN_NS}">'
                         '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.############"/></numFmts>'
                         '<fonts count="2"><font><sz val="9"/><name val="Calibri"/></font>'
                         '<font><b/><sz val="9"/><name val="Calibri"/></font></fonts>'
                         '<fills count="2"><fill><patternFill patternType="none"/></fill>'
                         '<fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders>'
                         '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
                         '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
                         '<xf numFmtId="3" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
                         '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
                         '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1">'
                         '<alignment horizontal="right" vertical="center" wrapText="0"/></xf></cellXfs>'
                         '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    return output.getvalue()


def excel_response(header, rows, name):
    money_columns = {index for row in rows for index, value in enumerate(row) if isinstance(value, Money)}
    export_headers = []
    for index, title in enumerate(header):
        export_headers.append(title)
        if index in money_columns:
            export_headers.append(f"{title} به حروف")
    export_rows = [export_headers]
    for row in rows:
        cells = []
        for index, value in enumerate(row):
            cells.append(value)
            if index in money_columns:
                cells.append(value.words if isinstance(value, Money) else "")
        export_rows.append(cells)
    return HttpResponse(spreadsheet(export_rows), headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'},
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def chromium():
    configured = os.getenv("ZARRIN_CHROMIUM")
    if configured:
        return Path(configured)
    for name in ("chromium", "chromium-browser", "google-chrome", "chrome", "msedge"):
        if executable := shutil.which(name):
            return Path(executable)
    for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
        if folder := os.getenv(variable):
            for entry in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                if (path := Path(folder, entry)).is_file():
                    return path
    return None


def pdf_response(request, template, context, name):
    executable = chromium()
    font = b64encode((settings.BASE_DIR / "static/fonts/vazirmatn.woff2").read_bytes()).decode("ascii")
    context = {**context, "exporting": True, "pdf_font": font}
    shop = context.get("shop")
    if shop is None:
        from .models import Shop
        shop = Shop.current()
    logo_name = context.get("print_logo_name", shop.logo.name)
    if logo_name:
        from PIL import Image, UnidentifiedImageError
        try:
            with default_storage.open(logo_name, "rb") as source, Image.open(source) as image:
                image.thumbnail((600, 600))
                output = BytesIO()
                image.convert("RGBA").save(output, "PNG")
                context["pdf_logo"] = b64encode(output.getvalue()).decode("ascii")
        except (OSError, UnidentifiedImageError):
            pass
    if executable:
        with TemporaryDirectory(prefix="zarrin-pdf-") as directory:
            source = Path(directory, "document.html")
            output = Path(directory, "document.pdf")
            source.write_text(render_to_string(template, context, request=request), encoding="utf-8")
            try:
                subprocess.run([
                    str(executable), "--headless", "--disable-gpu", "--disable-background-networking", "--no-first-run",
                    f"--user-data-dir={Path(directory, 'profile')}", "--no-pdf-header-footer",
                    f"--print-to-pdf={output}", source.as_uri(),
                ], check=True, timeout=30, capture_output=True)
                payload = output.read_bytes()
                if payload.startswith(b"%PDF"):
                    return HttpResponse(payload, content_type="application/pdf",
                                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
            except (OSError, subprocess.SubprocessError):
                pass
    return render(request, template, {**context, "exporting": False, "pdf_error": True})

