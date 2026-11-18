# Gera src/shared/seed.json a partir da planilha original (rodar uma vez).
import json, sys, openpyxl
src = sys.argv[1]
wb = openpyxl.load_workbook(src)
ws = wb['Perguntas']
questions = []
for r in range(5, 65):
    qid = ws.cell(r, 1).value
    if not qid:
        continue
    questions.append({
        'id': qid,
        'profile': ws.cell(r, 2).value,
        'block': ws.cell(r, 3).value,
        'text': ws.cell(r, 4).value,
        'purpose': ws.cell(r, 5).value,
        'hypothesis': ws.cell(r, 6).value,
        'indicator': ws.cell(r, 7).value or '',
        'weight': ws.cell(r, 8).value,
    })
inv = wb['Inventário']
areas = []
for r in range(5, 20):
    name = inv.cell(r, 2).value
    if name and name not in [a['name'] for a in areas]:
        areas.append({'name': name, 'indicator': inv.cell(r, 3).value or ''})
# Roteiro: perguntas de controle carregam o texto que o entrevistado vê
p = wb['Painel']
hypotheses = [p.cell(r, 1).value for r in range(13, 21) if p.cell(r, 1).value]
fpd = wb['Fica para depois']
later = [{'theme': fpd.cell(r, 1).value, 'when': fpd.cell(r, 2).value, 'who': fpd.cell(r, 3).value}
         for r in range(5, 15) if fpd.cell(r, 1).value]
companies = sorted({inv.cell(r, 1).value for r in range(5, 80) if inv.cell(r, 1).value})
out = {'questions': questions, 'areas': areas, 'hypotheses': hypotheses,
       'later': later, 'companies': companies}
json.dump(out, open('src/shared/seed.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
print(len(questions), 'perguntas;', len(areas), 'areas;', len(hypotheses), 'hipoteses;', len(later), 'itens FPD;', companies)
