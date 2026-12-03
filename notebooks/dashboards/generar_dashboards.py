"""Genera los 6 dashboards (HTML + Plotly) a partir de la capa GOLD.

    python notebooks/dashboards/generar_dashboards.py

Reemplaza a los antiguos armar_dashboard_X_html.py, que adivinaban columnas y, si no encontraban
una tabla, dibujaban "datos de respaldo" escritos a mano (por eso no cuadraban).
Aquí: los números salen de src/recaudacion/dash_datos.py (tablas y columnas fijas de gold), se
guardan también en dashboard_X.json y tests/verificar_cifras.py los compara con un cálculo
independiente hecho desde los CSV originales.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "src"))

from recaudacion import dash_datos  # noqa: E402

SALIDA = Path(__file__).resolve().parent

CSS = """
:root{--navy:#002147;--slate:#4a5568;--muted:#718096;--bg:#f4f6f9;--card:#fff;--border:#e2e8f0;
--green:#1f7a4c;--amber:#b7791f;--red:#b83227}
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,"Segoe UI",Roboto,Arial,sans-serif;background:var(--bg);color:#1a202c;padding:18px;line-height:1.4}
.wrap{max-width:1380px;margin:0 auto}
.head{background:var(--card);border:1px solid var(--border);border-left:6px solid var(--navy);border-radius:10px;padding:16px 20px;margin-bottom:12px}
.head h1{font-size:1.55rem;color:var(--navy)}.head h2{font-size:.98rem;color:#2d3748;font-weight:600;margin:4px 0}
.meta{font-size:.8rem;color:var(--muted)}
.bar{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px 16px;margin-bottom:12px;display:flex;gap:18px;flex-wrap:wrap;align-items:center}
.bar label{font-size:.82rem;font-weight:600;color:var(--slate)}.bar select{margin-left:6px;padding:4px 8px;border-radius:6px;border:1px solid var(--border)}
.aviso{font-size:.82rem;color:var(--amber);font-weight:600}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px;margin-bottom:12px}
.kpi{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px 14px}
.kpi .l{font-size:.76rem;color:var(--muted);text-transform:uppercase;letter-spacing:.03em}
.kpi .v{font-size:1.55rem;font-weight:700;color:var(--navy);margin:2px 0}.kpi .s{font-size:.78rem;color:var(--slate)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:12px}
.card h3{font-size:.92rem;color:var(--navy);margin-bottom:4px}.card .nota{font-size:.76rem;color:var(--muted);margin-top:4px}
.full{grid-column:1/-1}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-bottom:12px}
table{width:100%;border-collapse:collapse;font-size:.8rem}th,td{border-bottom:1px solid var(--border);padding:5px 6px;text-align:left}
th{background:#edf2f7;color:var(--navy)}td.n{text-align:right;font-variant-numeric:tabular-nums}
.ALERTA{color:var(--amber);font-weight:700}.ERROR{color:var(--red);font-weight:700}.OK{color:var(--green);font-weight:700}.INFO{color:var(--slate)}
.acciones{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px}
.acc{background:var(--card);border:1px solid var(--border);border-left:4px solid var(--navy);border-radius:8px;padding:10px}
.acc b{color:var(--navy);font-size:.86rem}.acc p{font-size:.8rem;color:var(--slate);margin-top:3px}
.pie{font-size:.75rem;color:var(--muted);margin-top:10px}
@media(max-width:900px){.grid,.grid3{grid-template-columns:1fr}}
"""

JS_COMUN = """
const fmtPct=(x,d=1)=>x==null?'–':(x*100).toLocaleString('es-PE',{minimumFractionDigits:d,maximumFractionDigits:d})+'%';
const fmtNum=(x,d=0)=>x==null?'–':Number(x).toLocaleString('es-PE',{minimumFractionDigits:d,maximumFractionDigits:d});
const fmtMM=x=>x==null?'–':'S/ '+fmtNum(x/1e6,0)+' M';
const fmtS=x=>x==null?'–':'S/ '+fmtNum(x,0);
const $=id=>document.getElementById(id);
const COL={A:'#002147',B:'#2b6cb0',C:'#38a169',D:'#d69e2e',E:'#dd6b20',F:'#9f7aea',G:'#718096',SIN:'#a0aec0',TOTAL:'#1a202c',TODAS:'#1a202c','A-E':'#1a202c'};
const LAY=(t)=>({margin:{t:10,r:10,b:40,l:55},height:300,font:{size:11},legend:{orientation:'h',y:-0.2},yaxis:{title:t||''}});
function opciones(sel,valores,etiquetas,defecto){sel.innerHTML='';valores.forEach((v,i)=>{const o=document.createElement('option');o.value=v;o.textContent=etiquetas?etiquetas[i]:v;if(String(v)===String(defecto))o.selected=true;sel.appendChild(o);});}
function kpis(lista){$('kpis').innerHTML=lista.map(k=>`<div class="kpi"><div class="l">${k[0]}</div><div class="v">${k[1]}</div><div class="s">${k[2]||''}</div></div>`).join('');}
function tabla(id,cab,filas,num){$(id).innerHTML='<table><tr>'+cab.map(c=>'<th>'+c+'</th>').join('')+'</tr>'+filas.map(f=>'<tr>'+f.map((c,i)=>`<td class="${(num||[]).includes(i)?'n':''} ${['OK','ALERTA','ERROR','INFO'].includes(c)?c:''}">${c==null?'–':c}</td>`).join('')+'</tr>').join('')+'</table>';}
"""


def pagina(num: int, titulo: str, subtitulo: str, filtros: str, cuerpo: str, acciones: list, fuente: str,
           datos: dict, js: str) -> str:
    acc = "".join(f'<div class="acc"><b>{a}</b><p>{b}</p></div>' for a, b in acciones)
    gen = datetime.now().strftime("%d/%m/%Y %H:%M")
    return f"""<!DOCTYPE html><html lang="es"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Dashboard {num} · {titulo}</title><script src="https://cdn.plot.ly/plotly-2.35.2.min.js"></script><style>{CSS}</style></head>
<body><div class="wrap">
<div class="head"><div class="meta">Dashboard {num} de 6 · Recaudación municipal (SIAF + SISMEPRE + RENAMU)</div><h1>{titulo}</h1><h2>{subtitulo}</h2>
<div class="meta">Datos: capa gold del pipeline medallón · generado {gen}</div></div>
<div class="bar">{filtros}<span class="aviso" id="aviso"></span></div>
<div class="kpis" id="kpis"></div>
{cuerpo}
<div class="card full" style="margin-top:12px"><h3>Acciones y decisiones que habilita</h3><div class="acciones">{acc}</div></div>
<div class="pie">Fuente: {fuente}</div>
</div>
<script>const D={json.dumps(datos, ensure_ascii=False)};{JS_COMUN}{js}</script></body></html>"""


# ============================================================================= D1
def d1(datos):
    filtros = '<label>Año<select id="anio"></select></label><label>Categoría<select id="cat"></select></label>'
    cuerpo = """<div class="grid">
<div class="card"><h3>Ejecución: recaudado / PIM (%)</h3><div id="g1"></div><div class="nota">Línea punteada = meta 100 % del PIM. El año en curso es parcial.</div></div>
<div class="card"><h3>PIM y recaudado (millones de S/)</h3><div id="g2"></div></div>
<div class="card"><h3>Ejecución mediana por categoría en el año elegido</h3><div id="g3"></div><div class="nota">Mediana entre municipalidades de cada categoría (indicador 3.1).</div></div>
<div class="card"><h3>Municipalidades que alcanzan su PIM (%)</h3><div id="g4"></div><div class="nota">Recaudado ≥ PIM, sobre las que tienen PIM.</div></div></div>"""
    js = """
const anios=D.anios.map(String);opciones($('anio'),anios,null,anios.filter(a=>!D.anios_info[a]||!D.anios_info[a].parcial).slice(-1)[0]);
opciones($('cat'),D.categorias,null,'TODAS');
function render(){const a=$('anio').value,c=$('cat').value,inf=D.anios_info[a]||{};
 $('aviso').textContent=inf.parcial?`${a} es el año en curso: datos hasta el mes ${inf.mes_max} (no comparar con años completos).`:'';
 const r=(D.serie[a]||{})[c]||{};const ant=(D.serie[String(+a-1)]||{})[c]||{};
 kpis([['Ejecución '+a,fmtPct(r.ejecucion),ant.ejecucion!=null?(+a-1)+': '+fmtPct(ant.ejecucion):''],
  ['Recaudado '+a,fmtMM(r.recaudado),ant.recaudado!=null?(+a-1)+': '+fmtMM(ant.recaudado):''],
  ['PIM '+a,fmtMM(r.pim),'PIA: '+fmtMM(r.pia)],['Brecha PIM − recaudado',fmtMM(r.pim!=null?r.pim-r.recaudado:null),'negativo = se recaudó más que el PIM'],
  ['Alcanzan su PIM',fmtPct(r.pct_alcanzan_pim),'n = '+fmtNum(r.n_entidades)+' entidades'],
  ['Ejecución mediana',fmtPct(r.mediana),'meta 100 % (3.1)']]);
 const xs=anios.filter(y=>D.serie[y][c]);const y1=xs.map(y=>D.serie[y][c].ejecucion*100);
 Plotly.react('g1',[{x:xs,y:y1,mode:'lines+markers',name:c,line:{color:COL[c]}},{x:xs,y:xs.map(()=>100),mode:'lines',name:'Meta 100%',line:{dash:'dot',color:'#b83227'}}],LAY('%'),{displayModeBar:false});
 Plotly.react('g2',[{x:xs,y:xs.map(y=>D.serie[y][c].pim/1e6),type:'bar',name:'PIM',marker:{color:'#a0aec0'}},{x:xs,y:xs.map(y=>D.serie[y][c].recaudado/1e6),type:'bar',name:'Recaudado',marker:{color:'#002147'}}],{...LAY('millones S/'),barmode:'group'},{displayModeBar:false});
 const cs=['A','B','C','D','E','F','G'];Plotly.react('g3',[{x:cs,y:cs.map(k=>((D.serie[a]||{})[k]||{}).mediana*100),type:'bar',marker:{color:cs.map(k=>COL[k])},text:cs.map(k=>fmtPct(((D.serie[a]||{})[k]||{}).mediana)),textposition:'outside'}],LAY('%'),{displayModeBar:false});
 Plotly.react('g4',[{x:xs,y:xs.map(y=>D.serie[y][c].pct_alcanzan_pim*100),type:'bar',marker:{color:'#2b6cb0'}}],LAY('%'),{displayModeBar:false});}
$('anio').onchange=render;$('cat').onchange=render;render();"""
    acciones = [("Marcar el quiebre de 2023", "Desde 2023 lo recaudado supera al PIM: no comparar años como equivalentes."),
                ("Ordenar por brecha y ejecución", "Priorizar municipalidades con brecha grande en S/ y ejecución baja, dentro de su categoría."),
                ("Leer el año en curso aparte", "El año actual se actualiza solo cada mes con el archivo Diario; es parcial."),
                ("Semáforo con meta 100 % del PIM", "Indicador 3.1: verde si recauda al menos su PIM.")]
    return pagina(1, "¿Se recauda lo que se presupuesta?", "Ejecución de ingresos (3.1) = MONTO_RECAUDADO / MONTO_PIM, municipalidades 2009–hoy",
                  filtros, cuerpo, acciones, "SIAF Ingreso (MEF), NIVEL_GOBIERNO = M sin mancomunidades; 2025–2026 archivo Diario.", datos, js)


# ============================================================================= D2
def d2(datos):
    filtros = '<label>Categoría<select id="cat"></select></label><label>Indicador del gráfico<select id="ind"></select></label>'
    cuerpo = """<div class="grid">
<div class="card"><h3 id="t1">Indicador por categoría (mediana, meta y potencial)</h3><div id="g1"></div><div class="nota" id="f1"></div></div>
<div class="card"><h3>Indicadores 3.2 a 3.4 de la categoría elegida</h3><div id="tb"></div><div class="nota">A = mediana actual · C = meta (A + ½(P − A)) · P = potencial (percentil 75, o 25 si menor es mejor) · agregado = Σ numerador / Σ denominador.</div></div>
<div class="card"><h3>¿De dónde vienen los ingresos? (% del ingreso total, agregado)</h3><div id="g2"></div></div>
<div class="card"><h3>¿En qué se gasta? (% del gasto total, agregado)</h3><div id="g3"></div></div></div>"""
    js = """
opciones($('cat'),D.categorias,D.categorias.map(c=>c==='TOTAL'?'Todas (A–G)':c),'TOTAL');
const ids=Object.keys(D.indicadores);opciones($('ind'),ids,ids.map(i=>i+' '+D.indicadores[i].nombre),'3.2');
const cs=['A','B','C','D','E','F','G'];
function render(){const c=$('cat').value,i=$('ind').value,I=D.indicadores;
 const k=(id)=>I[id].por_cat[c]||{};
 kpis([['3.2 Autonomía del ingreso',fmtPct(k('3.2').A),'meta C '+fmtPct(k('3.2').C)+' · n = '+fmtNum(k('3.2').n)],
  ['3.3 Inversión (gasto de capital)',fmtPct(k('3.3').A),'meta C '+fmtPct(k('3.3').C)+' · n = '+fmtNum(k('3.3').n)],
  ['3.4 Cobertura del gasto corriente',fmtPct(k('3.4').A),'meta C '+fmtPct(k('3.4').C)+' · n = '+fmtNum(k('3.4').n)],
  ['3.2b Dependencia de transferencias',fmtPct(k('3.2b').A),'menor es mejor'],
  ['3.3b Peso del personal',fmtPct(k('3.3b').A),'menor es mejor']]);
 $('t1').textContent=i+' '+I[i].nombre+' por categoría';$('f1').textContent='Fórmula (RENAMU 2022, finanzas '+D.anio+'): '+I[i].formula;
 const pc=cs.map(x=>I[i].por_cat[x]||{});
 Plotly.react('g1',[{x:cs,y:pc.map(r=>r.A*100),type:'bar',name:'Mediana (A)',marker:{color:cs.map(x=>x===c?'#b7791f':'#002147')},text:pc.map(r=>fmtPct(r.A)),textposition:'outside'},
  {x:cs,y:pc.map(r=>r.C==null?null:r.C*100),mode:'markers',name:'Meta (C)',marker:{symbol:'line-ew-open',size:26,color:'#b83227'}},
  {x:cs,y:pc.map(r=>r.P*100),mode:'markers',name:'Potencial (P)',marker:{color:'#38a169',size:9}}],LAY('%'),{displayModeBar:false});
 tabla('tb',['Indicador','n','A','C','P','Agregado'],ids.map(id=>{const r=k(id);return [id+' '+I[id].nombre,fmtNum(r.n),fmtPct(r.A),fmtPct(r.C),fmtPct(r.P),fmtPct(r.agregado)]}),[1,2,3,4,5]);
 ['ingreso','gasto'].forEach((t,j)=>{const C=D.composicion[t];const xs=cs.concat(['TOTAL']);
  Plotly.react(j?'g3':'g2',C.componentes.map(co=>({x:xs,y:xs.map(x=>(C.por_cat[x]||{})[co]*100),type:'bar',name:co})),{...LAY('%'),barmode:'stack'},{displayModeBar:false});});}
$('cat').onchange=render;$('ind').onchange=render;render();"""
    acciones = [("Comparar autonomía dentro de la categoría", "La C (Lima) se financia sola; E, F y G dependen de transferencias."),
                ("Cobertura del gasto corriente < 100 %", "Sus ingresos propios no pagan su gasto corriente: priorizar recaudación propia."),
                ("Leer como foto de 2021", "RENAMU 2022 reporta finanzas de 2021: no es una serie."),
                ("Cruzar con el predial (D3)", "La autonomía sube donde la cobranza predial es mejor.")]
    return pagina(2, "¿Cómo se financian y en qué gastan?", "Estructura de ingresos y gastos: indicadores 3.2 (autonomía), 3.3 (inversión) y 3.4 (cobertura del gasto corriente)",
                  filtros, cuerpo, acciones, "RENAMU 2022 (INEI), módulo de finanzas, ejercicio 2021; categorías A–G (SISMEPRE + CSV).", datos, js)


# ============================================================================= D3
def d3(datos):
    filtros = '<label>Año<select id="anio"></select></label><label>Categoría<select id="cat"></select></label>'
    cuerpo = """<div class="grid">
<div class="card"><h3>Distribución de la cobranza por categoría</h3><div id="g1"></div><div class="nota">Cada caja = municipalidades válidas (cobranza ≤ 150 %). F y G casi no reportan emisión.</div></div>
<div class="card"><h3>Mediana (A), meta (C) y potencial (P) por categoría</h3><div id="g2"></div></div>
<div class="card"><h3>Semáforo por municipalidad (frente a la meta de su categoría)</h3><div id="g3"></div><div class="nota">Verde: alcanza la meta C · ámbar: a menos de 10 % · rojo: más lejos.</div></div>
<div class="card"><h3>Evolución de la mediana por categoría</h3><div id="g4"></div></div>
<div class="card full"><h3>Detalle por categoría</h3><div id="tb"></div></div></div>"""
    js = """
const anios=D.anios.map(String);opciones($('anio'),anios,null,anios.includes('2021')?'2021':anios.filter(a=>!D.anios_info[a]||!D.anios_info[a].parcial).slice(-1)[0]);
opciones($('cat'),D.categorias,D.categorias.map(c=>c==='TOTAL'?'Todas (A–G)':c),'TOTAL');
const cs=['A','B','C','D','E','F','G'];
function render(){const a=$('anio').value,c=$('cat').value,P=D.por_anio[a],r=P[c]||{},inf=D.anios_info[a]||{};
 $('aviso').textContent=(inf.parcial?a+' es año en curso (parcial). ':'')+(r.n===0?'La categoría '+c+' no tiene municipalidades con emisión predial reportada en '+a+'.':'');
 kpis([['Cobranza mediana (A)',fmtPct(r.A),'n = '+fmtNum(r.n)+' municipalidades válidas'],
  ['Meta (C)',c==='TOTAL'?'por categoría':fmtPct(r.C),c==='TOTAL'?'cada categoría tiene su meta':'A + ½ (P − A)'],
  ['Potencial (P)',fmtPct(r.P),'percentil 75 de la categoría'],
  ['Cobranza agregada',fmtPct(r.agregado),'Σ cobrado / Σ emitido'],
  ['Cobertura',fmtNum(r.reportan)+' de '+fmtNum(r.municipalidades_categoria),'reportan a SISMEPRE / municipalidades'],
  ['Excluidas > 150 %',fmtNum(r.excluidas_mayor_150),'emisión mal reportada (no entran a la mediana)']]);
 Plotly.react('g1',cs.filter(k=>P[k]&&P[k].valores.length).map(k=>({y:P[k].valores.map(v=>v*100),type:'box',name:k,marker:{color:COL[k]},boxpoints:false})),LAY('% cobrado'),{displayModeBar:false});
 const pc=cs.map(k=>P[k]||{});
 Plotly.react('g2',[{x:cs,y:pc.map(x=>x.A==null?null:x.A*100),type:'bar',name:'Mediana (A)',marker:{color:cs.map(k=>k===c?'#b7791f':'#002147')},text:pc.map(x=>x.n?fmtPct(x.A):'sin datos'),textposition:'outside'},
  {x:cs,y:pc.map(x=>x.C==null?null:x.C*100),mode:'markers',name:'Meta (C)',marker:{symbol:'line-ew-open',size:26,color:'#b83227'}},
  {x:cs,y:pc.map(x=>x.P==null?null:x.P*100),mode:'markers',name:'Potencial (P)',marker:{color:'#38a169',size:9}}],LAY('%'),{displayModeBar:false});
 Plotly.react('g3',[['pct_verde','Verde','#1f7a4c'],['pct_ambar','Ámbar','#b7791f'],['pct_rojo','Rojo','#b83227']].map(s=>({x:cs,y:pc.map(x=>x[s[0]]==null?null:x[s[0]]*100),type:'bar',name:s[1],marker:{color:s[2]}})),{...LAY('% de municipalidades'),barmode:'stack'},{displayModeBar:false});
 Plotly.react('g4',cs.filter(k=>anios.some(y=>(D.por_anio[y][k]||{}).n)).map(k=>({x:anios,y:anios.map(y=>{const v=(D.por_anio[y][k]||{}).A;return v==null?null:v*100}),mode:'lines+markers',name:k,line:{color:COL[k]}})),LAY('%'),{displayModeBar:false});
 tabla('tb',['Categoría','Municipalidades','Reportan','Válidas (n)','Excluidas >150%','p25','Mediana A','p75 = P','Meta C','Agregado','Latencia'],
  cs.concat(['TOTAL']).map(k=>{const x=P[k]||{};return [k==='TOTAL'?'Todas':k,fmtNum(x.municipalidades_categoria),fmtNum(x.reportan),fmtNum(x.n),fmtNum(x.excluidas_mayor_150),fmtPct(x.p25),fmtPct(x.A),fmtPct(x.P),fmtPct(x.C),fmtPct(x.agregado),fmtPct(x.latencia)]}),[1,2,3,4,5,6,7,8,9,10]);}
$('anio').onchange=render;$('cat').onchange=render;render();"""
    acciones = [("Priorizar categorías con mayor latencia", "La latencia mide cuánto falta para la meta C de la categoría."),
                ("Revisar municipalidades en rojo", "Ordenarlas por brecha frente a la meta de su propia categoría."),
                ("Corregir emisiones mal reportadas", "Las cobranzas > 150 % se excluyen: hay que pedir la emisión correcta."),
                ("Ampliar el reporte a F y G", "Casi no reportan emisión predial: no se puede medir su cobranza.")]
    return pagina(3, "¿Cuánto del predial emitido se cobra?", "Cobranza corriente del predial (3.5) = recaudación ordinaria del año / emisión afecta, por categoría",
                  filtros, cuerpo, acciones, "SISMEPRE (MEF) rentas_esat_estadistica_atm: emisión = mes 13 del formulario 3A; recaudación = suma de meses del 3B (mes 13 si no hay los 12).", datos, js)


# ============================================================================= D4
def d4(datos):
    filtros = '<label>Categoría<select id="cat"></select></label><label>Práctica<select id="pra"></select></label>'
    cuerpo = """<div class="grid">
<div class="card"><h3 id="t1">% de municipalidades que tienen la práctica</h3><div id="g1"></div><div class="nota" id="n1"></div></div>
<div class="card"><h3>Índice de capacidad 3.9 y sus subíndices (mediana por categoría)</h3><div id="g2"></div><div class="nota">3.9 = promedio del subíndice RENAMU (5 prácticas) y del SISMEPRE (10 prácticas, si respondió ≥ 8).</div></div>
<div class="card full"><h3>Todas las prácticas por categoría (% que dice Sí)</h3><div id="g3"></div></div>
<div class="card full"><h3>n por categoría</h3><div id="tb"></div></div></div>"""
    js = """
opciones($('cat'),D.categorias,D.categorias.map(c=>c==='TOTAL'?'Todas (A–G)':c),'TOTAL');
opciones($('pra'),D.practicas.map((p,i)=>i),D.practicas.map(p=>p.fuente+' · '+p.etiqueta),0);
const cs=['A','B','C','D','E','F','G'];
function render(){const c=$('cat').value,p=D.practicas[+$('pra').value],X=D.indices;
 const g=(i)=>X[i][c]||{};
 kpis([['Índice 3.9 (mediana)',fmtNum(g('3.9').A,2),'n = '+fmtNum(g('3.9').n)],
  ['Subíndice RENAMU 3.9a',fmtPct(g('3.9a').A,0),'n = '+fmtNum(g('3.9a').n)+' · 5 prácticas'],
  ['Subíndice SISMEPRE 3.9b',g('3.9b').n?fmtPct(g('3.9b').A,0):'sin cuestionario','n = '+fmtNum(g('3.9b').n)+' respondieron el cuestionario'],
  ['Práctica elegida',fmtPct((p.por_cat[c]||{}).pct_si),p.etiqueta+' · n = '+fmtNum((p.por_cat[c]||{}).n)]]);
 $('t1').textContent=p.etiqueta+' (% que dice Sí)';$('n1').textContent='Fuente: '+p.fuente+(p.fuente==='SISMEPRE'?' · cuestionario aplicación '+D.anio+' (solo municipalidades con meta predial: A–E)':' · RENAMU 2022 (A–G)');
 Plotly.react('g1',[{x:cs,y:cs.map(k=>((p.por_cat[k]||{}).pct_si||0)*100),type:'bar',marker:{color:cs.map(k=>k===c?'#b7791f':'#002147')},text:cs.map(k=>(p.por_cat[k]?fmtPct(p.por_cat[k].pct_si,0)+' (n='+p.por_cat[k].n+')':'sin datos')),textposition:'outside'}],LAY('%'),{displayModeBar:false});
 Plotly.react('g2',[['3.9','Índice 3.9','#002147'],['3.9a','RENAMU','#2b6cb0'],['3.9b','SISMEPRE','#38a169']].map(s=>({x:cs,y:cs.map(k=>(X[s[0]][k]||{}).A),type:'bar',name:s[1],marker:{color:s[2]}})),{...LAY('0 a 1'),barmode:'group'},{displayModeBar:false});
 Plotly.react('g3',[{z:D.practicas.map(q=>cs.map(k=>q.por_cat[k]?q.por_cat[k].pct_si*100:null)),x:cs,y:D.practicas.map(q=>q.fuente+' · '+q.etiqueta),type:'heatmap',colorscale:'Blues',zmin:0,zmax:100,
  text:D.practicas.map(q=>cs.map(k=>q.por_cat[k]?fmtPct(q.por_cat[k].pct_si,0):'')),texttemplate:'%{text}',hovertemplate:'%{y}<br>%{x}: %{text}<extra></extra>'}],{...LAY(''),height:480,margin:{t:10,r:10,b:30,l:330}},{displayModeBar:false});
 tabla('tb',['Categoría','RENAMU (n)','Cuestionario SISMEPRE (n)','Índice 3.9 mediana','RENAMU 3.9a','SISMEPRE 3.9b'],cs.concat(['TOTAL']).map(k=>[k==='TOTAL'?'Todas':k,fmtNum((X['3.9a'][k]||{}).n),fmtNum((X['3.9b'][k]||{}).n),fmtNum((X['3.9'][k]||{}).A,2),fmtPct((X['3.9a'][k]||{}).A,0),fmtPct((X['3.9b'][k]||{}).A,0)]),[1,2,3,4,5]);}
$('cat').onchange=render;$('pra').onchange=render;render();"""
    acciones = [("Apoyo técnico en E, F y G", "Son las de menor índice: sin sistema de rentas ni personal dedicado."),
                ("Impulsar SRTM y pago en línea", "Son las prácticas menos extendidas en todas las categorías."),
                ("Reforzar fiscalización y cobranza coactiva", "Revisar las prácticas del cuestionario con menor % de Sí."),
                ("Declarar siempre el n", "El cuestionario SISMEPRE solo lo responden municipalidades A–E.")]
    return pagina(4, "¿Qué capacidad de gestión tributaria hay?", "Índice de capacidad 3.9 = promedio del subíndice RENAMU (3.9a) y del cuestionario SISMEPRE (3.9b)",
                  filtros, cuerpo, acciones, "RENAMU 2022 (P16_5, P17_7, P32, P33A, P31_3) y SISMEPRE rentas_respuestas (aplicación 2022).", datos, js)


# ============================================================================= D5
def d5(datos):
    filtros = ('<label>Año<select id="anio"></select></label><label>Grupo<select id="grp"></select></label>'
               '<label>Indicador analítico<select id="ind"></select></label>')
    cuerpo = """<div class="grid">
<div class="card"><h3>Cobranza mediana por tercil del índice de capacidad (3.8)</h3><div id="g1"></div><div class="nota" id="n1"></div></div>
<div class="card"><h3>Índice de capacidad vs cobranza (cada punto, una municipalidad)</h3><div id="g2"></div><div class="nota" id="n2"></div></div>
<div class="card"><h3 id="t3"></h3><div id="g3"></div><div class="nota" id="n3"></div></div>
<div class="card"><h3>Detalle de terciles</h3><div id="tb"></div></div></div>"""
    js = """
const anios=D.anios.map(String);opciones($('anio'),anios,null,'2021'in D.terciles?'2021':anios.slice(-1)[0]);
opciones($('grp'),D.grupos,D.grupos.map(g=>g==='A-E'?'A–E juntas':'Categoría '+g),'A-E');
opciones($('ind'),['3.6','3.7'],['3.6 Peso del predial en lo recaudado','3.7 Predial por trabajador tributario'],'3.6');
const cs=['A','B','C','D','E','F','G'],T=['bajo','medio','alto'];
function render(){const a=$('anio').value,g=$('grp').value,i=$('ind').value,t=D.terciles[a][g]||{};
 const amb=D.rho[a+'|A-E']||{},ambq=D.rho[a+'|A-E con cuestionario']||{};
 const o=D.otros[a][i],kc=g==='A-E'?'TOTAL':g;
 kpis([['Tercil bajo',fmtPct((t.bajo||{}).mediana),'n = '+fmtNum((t.bajo||{}).n)],['Tercil medio',fmtPct((t.medio||{}).mediana),'n = '+fmtNum((t.medio||{}).n)],
  ['Tercil alto',fmtPct((t.alto||{}).mediana),'n = '+fmtNum((t.alto||{}).n)],
  ['Correlación (Spearman) A–E',fmtNum(amb.rho,2),'n = '+fmtNum(amb.n)+' · con cuestionario: '+fmtNum(ambq.rho,2)],
  [i==='3.6'?'3.6 Peso del predial (mediana)':'3.7 Predial por trabajador (mediana)',i==='3.6'?fmtPct((o[kc]||{}).A):fmtS((o[kc]||{}).A),'n = '+fmtNum((o[kc]||{}).n)+' · '+(g==='A-E'?'todas':'categoría '+g)]]);
 Plotly.react('g1',[{x:T,y:T.map(k=>(t[k]||{}).mediana==null?null:t[k].mediana*100),type:'bar',marker:{color:['#b83227','#b7791f','#1f7a4c']},text:T.map(k=>fmtPct((t[k]||{}).mediana)+' (n='+fmtNum((t[k]||{}).n)+')'),textposition:'outside'}],LAY('% cobrado'),{displayModeBar:false});
 $('n1').textContent='Terciles = 3 grupos del mismo tamaño ordenando por el índice 3.9 '+(g==='A-E'?'entre todas las A–E':'dentro de la categoría '+g)+'. Índice: bajo '+fmtNum((t.bajo||{}).indice_min,2)+'–'+fmtNum((t.bajo||{}).indice_max,2)+', alto '+fmtNum((t.alto||{}).indice_min,2)+'–'+fmtNum((t.alto||{}).indice_max,2)+'.';
 const pts=D.puntos[a][g]||[];Plotly.react('g2',[{x:pts.map(p=>p[0]),y:pts.map(p=>p[1]*100),mode:'markers',type:'scatter',marker:{size:6,opacity:.55,color:'#002147'}}],{...LAY('% cobrado'),xaxis:{title:'índice 3.9'}},{displayModeBar:false});
 $('n2').textContent=pts.length+' municipalidades con cobranza válida e índice.';
 $('t3').textContent=(i==='3.6'?'3.6 Peso del predial en lo recaudado':'3.7 Predial por trabajador tributario')+' · mediana por categoría, '+a;
 Plotly.react('g3',[{x:cs,y:cs.map(k=>{const v=(o[k]||{}).A;return v==null?null:(i==='3.6'?v*100:v)}),type:'bar',marker:{color:cs.map(k=>k===g?'#b7791f':'#002147')},text:cs.map(k=>(o[k]||{}).n?(i==='3.6'?fmtPct(o[k].A):fmtS(o[k].A))+' (n='+o[k].n+')':'sin datos'),textposition:'outside'}],LAY(i==='3.6'?'%':'S/ por trabajador'),{displayModeBar:false});
 $('n3').textContent=i==='3.6'?'Predial SISMEPRE (4 columnas de recaudación) / recaudado SIAF sin genéricas 8 y 9.':'Predial SISMEPRE / personal tributario exclusivo RENAMU (P32_1_T, 1 a 500).';
 tabla('tb',['Tercil','n','Cobranza mediana','Índice mín','Índice máx'],T.map(k=>[k,fmtNum((t[k]||{}).n),fmtPct((t[k]||{}).mediana),fmtNum((t[k]||{}).indice_min,2),fmtNum((t[k]||{}).indice_max,2)]),[1,2,3,4]);}
$('anio').onchange=render;$('grp').onchange=render;$('ind').onchange=render;render();"""
    acciones = [("Fortalecer donde capacidad y cobranza son bajas", "Tercil bajo con cobranza baja = prioridad de apoyo técnico."),
                ("No usar el índice como predictor único", "La correlación es débil: la capacidad declarada no garantiza cobranza."),
                ("Comparar dentro de la categoría", "Los terciles por categoría evitan comparar Lima con distritos rurales."),
                ("Controlar valores extremos", "3.7 se limita a 1–500 trabajadores; 3.5 excluye cobranzas > 150 %.")]
    return pagina(5, "¿La capacidad se asocia con la cobranza?", "Cobranza por tercil del índice 3.9 (3.8), peso del predial (3.6) y predial por trabajador (3.7)",
                  filtros, cuerpo, acciones, "SISMEPRE + RENAMU + SIAF; personal tributario RENAMU al 31-12-2021.", datos, js)


# ============================================================================= D6
def d6(datos):
    filtros = ('<label>Categoría<select id="cat"></select></label>'
               '<span class="meta">Filtra el cruce SISMEPRE–SIAF, el origen de la categoría y resalta la categoría en el gráfico de municipalidades</span>')
    cuerpo = """<div class="grid3">
<div class="card"><h3>Controles de calidad por fuente (último estado de cada control)</h3><div id="g1"></div><div class="nota" id="n1"></div></div>
<div class="card"><h3>Fuente de la categoría de cada municipalidad</h3><div id="g2"></div><div class="nota">Dos rutas: CLASIFICACION de SISMEPRE y catálogo de categorías CSV emparejado por nombre.</div></div>
<div class="card"><h3>Municipalidades por categoría (RENAMU)</h3><div id="g3"></div><div class="nota" id="n3"></div></div></div>
<div class="grid">
<div class="card full"><h3>Consistencia del predial SIAF / SISMEPRE por año</h3><div id="g4"></div><div class="nota" id="nc"></div></div>
<div class="card full"><h3 id="th">Hallazgos (controles en ALERTA o ERROR, último estado)</h3><div id="tb1" style="max-height:340px;overflow:auto"></div></div>
<div class="card"><h3>Cifras frente al documento del equipo</h3><div id="tb2" style="max-height:420px;overflow:auto"></div><div class="nota">“Referencia documento” = cifra calculada fuera del pipeline; no es reproducible. La verificación real está en tests/verificar_cifras.py.</div></div>
<div class="card"><h3 id="ti">Job de ingesta: última corrida</h3><div id="tb3" style="max-height:420px;overflow:auto"></div></div></div>"""
    js = """
const CATS=['A','B','C','D','E','F','G'];
opciones($('cat'),['TOTAL'].concat(CATS),['Todas (A–G)'].concat(CATS.map(c=>'Categoría '+c)),'TOTAL');
const ORIGEN={SISMEPRE:'SISMEPRE (CLASIFICACION)',CSV_PROFESOR:'Catálogo CSV (por nombre)',SISMEPRE_2019_2023:'SISMEPRE 2019–2023',SIN:'Sin categoría'};
const EST={OK:'#1f7a4c',INFO:'#a0aec0',ALERTA:'#b7791f',ERROR:'#b83227'};
function render(){const cb=D.cobertura,c=$('cat').value,cr=D.cruce_sismepre_siaf,q=D.calidad,ing=D.ingesta.ejecucion||{};
 const x=cr[c]||{n:0},sin=cb.por_categoria.SIN;
 kpis([['Con categoría A–G',fmtPct(cb.renamu_con_categoria/cb.renamu_total),fmtNum(cb.renamu_con_categoria)+' de '+fmtNum(cb.renamu_total)+' · '+fmtNum(sin)+' sin categoría'],
  ['Rutas de categoría que coinciden',fmtPct(q.rutas_coinciden),fmtNum(q.rutas_iguales)+' de '+fmtNum(q.rutas_comparadas)+' con SISMEPRE y CSV a la vez'],
  ['SISMEPRE vs SIAF (±5 %) · '+cr.anio,x.n?fmtPct(x.pct_dentro_5):'sin dato',fmtNum(x.n)+' entidades · mediana del cociente '+fmtNum(x.mediana,2)],
  ['SISMEPRE: filas en cero',fmtPct(q.sismepre_filas_cero),'formularios 3A/3B sin montos: no reportó; se excluyen'],
  ['RENAMU: celdas en blanco',fmtPct(q.renamu_celdas_blanco),'blancos o espacios: pasan a nulo en las columnas usadas']]);
 $('aviso').textContent='Las fuentes cruzan por ubigeo ('+fmtNum(cb.renamu_en_siaf)+' de '+fmtNum(cb.renamu_total)+' municipalidades RENAMU están en SIAF); '
  +fmtNum(sin)+' sin categoría; en '+cr.anio+' F y G no tienen predial comparable ('+fmtNum(cr.F.n)+' y '+fmtNum(cr.G.n)+').';
 const pf=D.controles_por_fuente,fs=Object.keys(pf).sort((a,b)=>Object.values(pf[a]).reduce((s,v)=>s+v,0)-Object.values(pf[b]).reduce((s,v)=>s+v,0));
 Plotly.react('g1',['OK','INFO','ALERTA','ERROR'].map(e=>({y:fs,x:fs.map(f=>pf[f][e]||0),name:e,type:'bar',orientation:'h',marker:{color:EST[e]}})),
  {...LAY(''),barmode:'stack',margin:{t:10,r:10,b:40,l:130}},{displayModeBar:false});
 const tot=Object.values(pf).reduce((s,o)=>s+Object.values(o).reduce((a,b)=>a+b,0),0),al=D.hallazgos.length;
 $('n1').textContent=fmtNum(tot)+' controles automáticos; '+fmtNum(al)+' en ALERTA o ERROR. INFO = dato informativo, no es error.';
 const por=c==='TOTAL'?cb.por_fuente:(cb.por_fuente_categoria[c]||{}),os=Object.keys(ORIGEN).filter(k=>k in cb.por_fuente).sort((a,b)=>(por[a]||0)-(por[b]||0));
 Plotly.react('g2',[{y:os.map(k=>ORIGEN[k]),x:os.map(k=>por[k]||0),type:'bar',orientation:'h',marker:{color:'#1e8c7e'},text:os.map(k=>fmtNum(por[k]||0)),textposition:'outside'}],
  {...LAY(''),margin:{t:10,r:40,b:40,l:190}},{displayModeBar:false});
 const cs=CATS.concat(['SIN']);
 Plotly.react('g3',[{x:cs,y:cs.map(k=>cb.por_categoria[k]),type:'bar',marker:{color:cs.map(k=>c==='TOTAL'||k===c?'#dd8a2e':'#cbd5e0')},text:cs.map(k=>fmtNum(cb.por_categoria[k])),textposition:'outside'}],
  {...LAY('')},{displayModeBar:false});
 $('n3').textContent='C tiene solo '+fmtNum(cb.por_categoria.C)+': se usan medianas y se declara el n.';
 const ys=Object.keys(D.consistencia_predial).filter(y=>!D.consistencia_predial[y].parcial);
 const yp=Object.keys(D.consistencia_predial).filter(y=>D.consistencia_predial[y].parcial);
 $('nc').textContent='≈ 1 = las dos fuentes dicen lo mismo. Barra = % de entidades a ±5 %.'+(yp.length?' Sin '+yp.join(', ')+' (año parcial: las fuentes tienen distintos meses cargados).':'');
 Plotly.react('g4',[{x:ys,y:ys.map(y=>D.consistencia_predial[y].pct_dentro_5*100),type:'bar',name:'% a ±5 %',marker:{color:'#2b6cb0'},yaxis:'y2'},{x:ys,y:ys.map(y=>D.consistencia_predial[y].mediana),mode:'lines+markers',name:'mediana SIAF/SISMEPRE',line:{color:'#002147'}}],
  {...LAY('razón'),margin:{t:10,r:50,b:40,l:55},yaxis:{range:[0,2],title:'razón'},yaxis2:{overlaying:'y',side:'right',range:[0,100],title:'%'}},{displayModeBar:false});
 $('th').textContent=al+' hallazgos (controles en ALERTA o ERROR, último estado de cada control)';
 tabla('tb1',['Capa','Objeto','Control','Estado','Observado','Esperado','Detalle'],D.hallazgos.map(x=>[x.capa,x.objeto,x.control,x.estado,fmtNum(x.observado,4),fmtNum(x.esperado,4),x.detalle||'']),[4,5]);
 tabla('tb2',['Control','Observado (pipeline)','Referencia documento','Estado'],D.controles.map(x=>[x.descripcion,fmtNum(x.observado,3),fmtNum(x.referencia_documento,3),x.estado]),[1,2]);
 $('ti').textContent='Job de ingesta: última corrida '+(ing.resultado||'')+' · '+(ing.fin||'').replace('T',' ').slice(0,16)+' · '+fmtNum(ing.archivos_descubiertos)+' archivos · '+fmtNum(ing.segundos)+' s · '+fmtNum(ing.gb_descargados,2)+' GB';
 tabla('tb3',['Fuente','Archivo','Método','Estado','MB','Filas','Segundos','SHA-256'],D.ingesta.archivos.map(x=>[x.fuente,x.archivo,x.metodo_obtencion,x.estado,fmtNum(x.bytes/1e6,1),fmtNum(x.filas),fmtNum(x.segundos,1),(x.sha256||'').slice(0,12)]),[4,5,6]);}
$('cat').onchange=render;render();"""
    acciones = [("Corregir llaves de las municipalidades sin categoría", "No están en SISMEPRE ni se emparejan por nombre con el CSV (homónimos sin llave geográfica)."),
                ("Declarar el n por categoría", "F y G casi no reportan predial; C es la categoría más pequeña."),
                ("Mantener el job de ingesta diario", "Cada archivo queda auditado (filas, huella SHA-256); el año en curso se actualiza solo."),
                ("Usar SISMEPRE para el predial", "La mayoría de entidades coincide con el SIAF a ±5 %: la cifra del predial es confiable.")]
    return pagina(6, "¿En qué cifras se puede confiar?",
                  "Dashboard 6 · Analítico · control de calidad de datos · SIAF, SISMEPRE, RENAMU y categorías",
                  filtros, cuerpo, acciones,
                  "auditoría del pipeline (data/audit: dq_checks, ingesta) y capa gold; SIAF, SISMEPRE, RENAMU 2022 y CSV de categorías.", datos, js)


DASHBOARDS = [
    ("d1", d1, "dashboard_1_estrategico_siaf"),
    ("d2", d2, "dashboard_2_estructura_ingreso_gasto"),
    ("d3", d3, "dashboard_3_cobranza_predial"),
    ("d4", d4, "dashboard_4_capacidad_tributaria"),
    ("d5", d5, "dashboard_5_capacidad_cobranza"),
    ("d6", d6, "dashboard_6_calidad_datos"),
]


def main():
    for clave, fn, nombre in DASHBOARDS:
        datos = dash_datos.TODOS[clave]()
        (SALIDA / f"{nombre}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1), encoding="utf-8")
        (SALIDA / f"{nombre}.html").write_text(fn(datos), encoding="utf-8")
        print(f"OK {nombre}.html")


if __name__ == "__main__":
    main()
