# Generator Documente NIR din XML (UBL)

Acest script Python transformă fișierele XML de tip e-Factura (format UBL) în documente PDF de tip **Notă de Recepție și Constatare Diferențe (NIR)**, respectând standardele românești de contabilitate.

## Funcționalități

- **Procesare Bulk**: Poți procesa un singur fișier sau un întreg director cu fișiere XML.
- **Interactivitate**: Scriptul te va întreba prețul de vânzare cu TVA pentru fiecare produs găsit în factură.
- **Calcule Automate**: Calculează automat prețul net, TVA-ul, adaosul comercial și totalurile necesare.
- **Format Profesional Landscape**: Generează un PDF A4 pe lățime (landscape) cu tabele aliniate.

## Cerințe Sistem

Aveți nevoie de Python 3 instalat și de biblioteca `reportlab`.

### Instalare dependențe:

```powershell
pip install reportlab
```

## Cum se utilizează

### 1. Procesarea unei singure facturi XML:

Rulați următoarea comandă în terminal:

```powershell
py xml_to_pdf.py "C:\cale\catre\factura.xml"
```

### 2. Procesarea unui întreg director (Bulk):

Dacă aveți mai multe fișiere XML într-un folder, puteți rula:

```powershell
py xml_to_pdf.py "C:\cale\catre\folder_ul_cu_xml_uri"
```

Scriptul va genera automat câte un fișier PDF pentru fiecare fișier XML găsit, folosind numele original (ex: `factura_01_NIR.pdf`).

## Calcule și Rotunjiri
Scriptul folosește regula rotunjirii la nivel de linie pentru a asigura consistența cu documentele de referință (evitând diferențele de 0.01 RON).

---
Creat de Antigravity (Coding Assistant) pentru utilizatorul miincel89.
