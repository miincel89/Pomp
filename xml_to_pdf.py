import xml.etree.ElementTree as ET
import sys
import os
import zipfile
import io
import json
import re
from datetime import datetime
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# Namespaces for UBL 2.1
NS = {
    'cac': 'urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2',
    'cbc': 'urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2',
}

def parse_ubl_xml(xml_source):
    """Parses e-Factura UBL XML document from path, file-like object, or bytes."""
    try:
        if isinstance(xml_source, (bytes, str)) and (not isinstance(xml_source, str) or not os.path.exists(xml_source)):
            root = ET.fromstring(xml_source)
        else:
            tree = ET.parse(xml_source)
            root = tree.getroot()
        
        # Extract Header Info
        invoice_id = root.find('cbc:ID', NS).text if root.find('cbc:ID', NS) is not None else "N/A"
        issue_date = root.find('cbc:IssueDate', NS).text if root.find('cbc:IssueDate', NS) is not None else "N/A"
        
        supplier_node = root.find('.//cac:AccountingSupplierParty/cac:Party/cac:PartyLegalEntity', NS)
        supplier_name = supplier_node.find('cbc:RegistrationName', NS).text if supplier_node is not None else "N/A"
        
        customer_node = root.find('.//cac:AccountingCustomerParty/cac:Party/cac:PartyLegalEntity', NS)
        customer_name = customer_node.find('cbc:RegistrationName', NS).text if customer_node is not None else "N/A"
        
        # Extract Items
        items = []
        is_paypoint = "paypoint" in supplier_name.lower()
        
        for line in root.findall('.//cac:InvoiceLine', NS):
            item_name = line.find('.//cac:Item/cbc:Name', NS).text
            
            # Quantity Logic: ONLY for PayPoint invoices, multiply by the LAST number found in the name
            multiplier = 1.0
            if is_paypoint:
                numbers = re.findall(r'\d+', item_name)
                if numbers:
                    multiplier = float(numbers[-1]) # Use the LAST number found
            
            qty_node = line.find('cbc:InvoicedQuantity', NS)
            original_qty = float(qty_node.text)
            qty = original_qty * multiplier
            unit = qty_node.attrib.get('unitCode', 'BUC')
            
            price_node = line.find('.//cac:Price/cbc:PriceAmount', NS)
            original_net_unit_price = float(price_node.text)
            net_unit_price = original_net_unit_price / multiplier
            
            vat_percent = 0.0
            tax_category = line.find('.//cac:ClassifiedTaxCategory', NS)
            if tax_category is not None:
                vat_node = tax_category.find('cbc:Percent', NS)
                if vat_node is not None:
                    vat_percent = float(vat_node.text)
            
            items.append({
                'name': item_name,
                'qty': qty,
                'unit': unit,
                'net_unit_price': net_unit_price,
                'vat_percent': vat_percent
            })
            
        return {
            'invoice_id': invoice_id,
            'issue_date': issue_date,
            'supplier': supplier_name,
            'customer': customer_name,
            'items': items
        }
    except Exception as e:
        print(f"Eroare la procesarea XML-ului: {e}")
        return None

def get_selling_prices(items):
    """Obține prețurile din Preturi.json sau cere interactiv dacă lipsesc."""
    prices = {}
    updated = False
    
    if os.path.exists("Preturi.json"):
        try:
            with open("Preturi.json", "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    prices = json.loads(content)
        except json.JSONDecodeError as e:
            print(f">>> EROARE: Fisierul Preturi.json este invalid (eroare de format): {e}")
            print(">>> Verificati daca ati uitat vreo virgula sau daca JSON-ul este corect.\n")
        except Exception as e:
            print(f"Eroare la citirea Preturi.json: {e}")
    
    for item in items:
        # Folosim strip() pentru a ignora spatiile accidentale la inceput sau sfarsit
        p_name = item['name'].strip()
        
        if p_name in prices:
            item['sell_price_with_vat'] = float(prices[p_name])
            print(f"PRET CUNOSCUT: {p_name} -> {item['sell_price_with_vat']:.2f} RON")
        else:
            print("\n" + "="*40)
            print(f"PRODUS NOU: {p_name}")
            print("="*40)
            while True:
                try:
                    price_str = input(f"Introduceti Pretul de Vanzare (CU TVA) pentru {p_name}: ")
                    sell_price = float(price_str)
                    item['sell_price_with_vat'] = sell_price
                    prices[p_name] = sell_price
                    updated = True
                    break
                except ValueError:
                    print("Intrare invalida. Va rugam sa introduceti doar cifre (ex: 7.50).")

    if updated:
        try:
            with open("Preturi.json", "w", encoding="utf-8") as f:
                json.dump(prices, f, indent=4)
            print("\nSUCCES: Preturi.json a fost actualizat.")
        except Exception as e:
            print(f"Eroare la salvarea Preturi.json: {e}")
            
    return items

def calculate_nir_data(data):
    """Calculeaza toate campurile necesare pentru tabelul NIR cu rotunjire la nivel de linie."""
    table_rows = []
    total_net_in, total_vat_in, total_val_in = 0.0, 0.0, 0.0
    total_net_out, total_vat_out, total_val_out, total_adaos = 0.0, 0.0, 0.0, 0.0
    
    totals_by_vat = {}
    
    for i, item in enumerate(data['items']):
        qty, vat_rate = item['qty'], item['vat_percent'] / 100.0
        net_buy_unit, sell_with_vat_unit = item['net_unit_price'], item['sell_price_with_vat']
        
        val_net_in = round(qty * net_buy_unit, 2)
        vat_tot_in = round(val_net_in * vat_rate, 2)
        vat_unit_in = round(vat_tot_in / qty, 2) if qty != 0 else 0.0
        val_tot_in = round(val_net_in + vat_tot_in, 2)
        
        val_tot_out = round(qty * sell_with_vat_unit, 2)
        val_net_out = round(val_tot_out / (1 + vat_rate), 2)
        vat_tot_out = round(val_tot_out - val_net_out, 2)
        adaos_tot = round(val_net_out - val_net_in, 2)
        
        net_sell_unit = round(val_net_out / qty, 2) if qty != 0 else 0.0
        vat_unit_out = round(vat_tot_out / qty, 2) if qty != 0 else 0.0
        adaos_unit = round(adaos_tot / qty, 2) if qty != 0 else 0.0
        adaos_percent = round((adaos_tot / val_net_in * 100.0), 2) if val_net_in != 0 else 0.0
        
        um = "BUC"
        
        table_rows.append([
            str(i + 1), item['name'], f"{int(item['vat_percent'])}%", um,
            f"{qty:.3f}", f"{qty:.3f}", f"{net_buy_unit:.2f}", f"{val_net_in:.2f}",
            f"{vat_unit_in:.2f}", f"{vat_tot_in:.2f}", f"{val_tot_in:.2f}",
            f"{adaos_percent:.2f}", f"{adaos_unit:.2f}", f"{net_sell_unit:.2f}",
            f"{vat_unit_out:.2f}", f"{sell_with_vat_unit:.2f}", f"{val_net_out:.2f}",
            f"{vat_tot_out:.2f}", f"{val_tot_out:.2f}", f"{adaos_tot:.2f}"
        ])
        
        total_net_in += val_net_in
        total_vat_in += vat_tot_in
        total_val_in += val_tot_in
        total_net_out += val_net_out
        total_vat_out += vat_tot_out
        total_val_out += val_tot_out
        total_adaos += adaos_tot
        
        v_key = item['vat_percent']
        if v_key not in totals_by_vat:
            totals_by_vat[v_key] = {'net_in': 0, 'vat_in': 0, 'adaos': 0, 'net_out': 0, 'vat_out': 0}
        totals_by_vat[v_key]['net_in'] += val_net_in
        totals_by_vat[v_key]['vat_in'] += vat_tot_in
        totals_by_vat[v_key]['adaos'] += adaos_tot
        totals_by_vat[v_key]['net_out'] += val_net_out
        totals_by_vat[v_key]['vat_out'] += vat_tot_out

    totals = {
        'net_in': total_net_in, 'vat_in': total_vat_in, 'val_in': total_val_in,
        'net_out': total_net_out, 'vat_out': total_vat_out, 'val_out': total_val_out,
        'adaos': total_adaos,
        'adaos_percent': round((total_adaos / total_net_in * 100.0), 2) if total_net_in != 0 else 0.0,
        'by_vat': totals_by_vat
    }
    return table_rows, totals

def generate_pdf(data, table_rows, totals, output_path):
    """Generates the formatted PDF NIR document."""
    doc = SimpleDocTemplate(output_path, pagesize=landscape(A4), 
                            leftMargin=30, rightMargin=30, topMargin=30, bottomMargin=30)
    elements = []
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle('Title', parent=styles['Normal'], fontSize=12, alignment=1, spaceAfter=10, fontName='Helvetica-Bold')
    header_style = ParagraphStyle('Header', parent=styles['Normal'], fontSize=9, leading=11)
    
    elements.append(Paragraph(f"Unitatea: <b>{data['customer'].upper()}</b>", header_style))
    elements.append(Paragraph(f"Furnizor: <b>{data['supplier'].upper()}</b>", header_style))
    elements.append(Paragraph(f"Localitatea: FILIPESTI", header_style))
    elements.append(Spacer(1, 15))
    elements.append(Paragraph("NOTA DE RECEPTIE SI CONSTATARE DIFERENTE", title_style))
    elements.append(Spacer(1, 10))
    
    meta_headers = ["Gestiune", "Numar document", "Data document", "Numar si data document furnizor"]
    meta_values = ["Gestiune", "24055", datetime.now().strftime("%d.%m.%Y %H:%M:%S"), f"Factura {data['invoice_id']} din {data['issue_date']}"]
    meta_table = Table([meta_headers, meta_values], colWidths=[120, 100, 130, 440], hAlign='LEFT')
    meta_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BACKGROUND', (0, 0), (-1, 0), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
    ]))
    elements.append(meta_table)
    elements.append(Spacer(1, 20))
    
    headers = [
        "Nr.\ncrt.", "Denumirea bunurilor\nreceptionate", "Cota\nTVA", "U.M.", "Cant", "Cant\nconf\ndoc", 
        "Pret unit\nachiz\n(fara TVA)", "Val neta\ntotala\nde intrare", "TVA\nunitar\nachiz", "TVA\ntotal\nachiz", "Valoare\ntotala\nachizitie",
        "Adaos\ncomercial\n(%)", "Adaos\ncomercial\nunitar", "Pret net\nunitar\nvanz cu\nadaos", "Valoare\nTVA unit\nla vanz",
        "Pret unit\nvanzare\ncu TVA", "Total\nvanzare\n(fara TVA)", "Total\nTVA la\nvanzare", "Total\nvanzare\ncu TVA", "Adaos\ncomercial\ntotal"
    ]
    col_widths = [18, 110, 25, 25, 35, 35, 40, 40, 35, 38, 38, 38, 38, 42, 35, 42, 42, 38, 42, 38]
    item_table = Table([headers] + table_rows, colWidths=col_widths, repeatRows=1, hAlign='LEFT')
    item_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 6),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 1), ('RIGHTPADDING', (0, 0), (-1, -1), 1),
        ('BACKGROUND', (0, 0), (-1, 0), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('TOPPADDING', (0, 0), (-1, 0), 2), ('BOTTOMPADDING', (0, 0), (-1, 0), 2),
    ]))
    elements.append(item_table)
    
    footer_row = [""] * 20
    footer_row[1], footer_row[7], footer_row[9], footer_row[10] = "Total produse:", f"{totals['net_in']:.2f}", f"{totals['vat_in']:.2f}", f"{totals['val_in']:.2f}"
    footer_row[11], footer_row[16], footer_row[17], footer_row[18], footer_row[19] = "", f"{totals['net_out']:.2f}", f"{totals['vat_out']:.2f}", f"{totals['val_out']:.2f}", f"{totals['adaos']:.2f}"
    footer_table = Table([footer_row], colWidths=col_widths, hAlign='LEFT')
    footer_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey), ('FONTSIZE', (0, 0), (-1, -1), 7),
        ('FONTNAME', (0, 0), (-1, -1), 'Helvetica-Bold'), ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('BACKGROUND', (0, 0), (-1, -1), colors.whitesmoke),
    ]))
    elements.append(footer_table)

    elements.append(Spacer(1, 20))
    summary_headers = [["Detaliere pe\ncote de TVA", "Achizitie", "", "Adaos", "Vanzare", ""], ["", "Baza", "Tva", "", "Baza", "Tva"]]
    summary_rows = [[f"TVA {int(v)}.00%", f"{t['net_in']:.2f}", f"{t['vat_in']:.2f}", f"{t['adaos']:.2f}", f"{t['net_out']:.2f}", f"{t['vat_out']:.2f}"] for v, t in sorted(totals['by_vat'].items())]
    summary_rows.append(["Total", f"{totals['net_in']:.2f}", f"{totals['vat_in']:.2f}", f"{totals['adaos']:.2f}", f"{totals['net_out']:.2f}", f"{totals['vat_out']:.2f}"])
    summary_table = Table(summary_headers + summary_rows, colWidths=[120, 70, 70, 70, 70, 70], hAlign='LEFT')
    summary_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey), ('SPAN', (0, 0), (0, 1)), ('SPAN', (1, 0), (2, 0)),
        ('SPAN', (3, 0), (3, 1)), ('SPAN', (4, 0), (5, 0)), ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('BACKGROUND', (0, 0), (5, 1), colors.whitesmoke), ('FONTNAME', (0, 0), (-1, 1), 'Helvetica-Bold'),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]))
    elements.append(summary_table)
    
    elements.append(Spacer(1, 30))
    sig_data = [[Paragraph("<b>Comisia de receptie</b><br/>Numele si prenumele<br/>CAZACU TUDOREL", header_style), "", Paragraph("<b>Primit in gestiune</b><br/>Numele si prenumele<br/>CAZACU TUDOREL", header_style)], ["Semnatura", "", "Semnatura"]]
    sig_table = Table(sig_data, colWidths=[250, 300, 250])
    sig_table.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'CENTER')]))
    elements.append(sig_table)
    
    doc.build(elements)
    print(f"SUCCES: Document NIR generat: {output_path}")

def process_single_file(path):
    """Proceseaza un fisier (XML sau ZIP) si genereaza un PDF."""
    print(f"\n--- Procesare: {os.path.basename(path)} ---")
    
    data = None
    if path.lower().endswith('.zip'):
        try:
            with zipfile.ZipFile(path, 'r') as z:
                # Cauta fisiere XML care NU contin 'semnatura_' in nume
                xml_files = [f for f in z.namelist() if f.lower().endswith('.xml') and 'semnatura_' not in f.lower()]
                if not xml_files:
                    print(f"AVERTISMENT: Nu am gasit niciun XML valid in arhiva {path}")
                    return
                
                # Procesam primul XML gasit
                target_xml = xml_files[0]
                print(f"S-a extras: {target_xml}")
                with z.open(target_xml) as f:
                    xml_content = f.read()
                    data = parse_ubl_xml(xml_content)
        except Exception as e:
            print(f"Eroare la deschiderea arhivei {path}: {e}")
            return
    else:
        # Presupunem ca este un XML direct
        data = parse_ubl_xml(path)
        
    if not data:
        print(f"Eroare: Nu s-au putut extrage datele din {path}")
        return
    
    data['items'] = get_selling_prices(data['items'])
    
    # Salvare PDF in acelasi folder cu sursa
    output_pdf = os.path.splitext(path)[0] + "_NIR.pdf"
    rows, totals = calculate_nir_data(data)
    generate_pdf(data, rows, totals, output_pdf)

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Utilizare: py xml_to_pdf.py <fisier_xml_sau_zip_sau_director>")
        sys.exit(1)
        
    path_input = sys.argv[1]
    
    if not os.path.exists(path_input):
        print(f"Eroare: Calea {path_input} nu exista.")
        sys.exit(1)
    
    if os.path.isdir(path_input):
        # Scanare fisiere XML si ZIP in director
        files = [os.path.join(path_input, f) for f in os.listdir(path_input) 
                 if f.lower().endswith('.xml') or f.lower().endswith('.zip')]
        if not files:
            print("Nu s-au gasit fisiere XML sau ZIP in director.")
        else:
            print(f"Am gasit {len(files)} fisiere. Incep procesarea...")
            for f in files:
                process_single_file(f)
    else:
        process_single_file(path_input)
    
    print("\nPROCESARE FINLIZATA.")
