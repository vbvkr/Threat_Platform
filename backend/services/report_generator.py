"""Shared report builder using complete investigation totals."""
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
from reportlab.graphics.shapes import Drawing, Rect, String

class ReportGenerator:
    def generate_pdf(self,inv,flows):
        buffer=BytesIO(); styles=getSampleStyleSheet()
        styles.add(ParagraphStyle(name='Brand',fontSize=26,leading=30,textColor=colors.HexColor('#008b99'),spaceAfter=12))
        styles['BodyText'].fontSize=9; styles['BodyText'].leading=13
        story=[Paragraph('THREATPLATFORM',styles['Brand']),Paragraph('NETWORK INVESTIGATION / EVIDENCE REPORT',styles['Heading3'])]
        def p(text): return Paragraph(escape(str(text)),styles['BodyText'])
        def table(rows,widths=None):
            t=Table([[p(c) for c in row] for row in rows],colWidths=widths,repeatRows=1,hAlign='LEFT')
            t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#d5f3f1')),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f1f5f9')]),('VALIGN',(0,0),(-1,-1),'TOP'),('BOTTOMPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),5),('LINEBELOW',(0,0),(-1,0),1,colors.HexColor('#008b99'))]))
            return t
        from services.predictor import predictor
        from routes.investigation import risk_level
        total=inv.total_flows or 0; malicious=inv.malicious_count or 0
        story += [Spacer(1,10),table([['Investigation','Details'],['Case ID',inv.id],['Dataset',inv.filename],['Created (UTC)',inv.created_at],['Analysed / malicious / normal',f'{total:,} / {malicious:,} / {total-malicious:,}'],['Risk score / level',f'{inv.risk_score:.2f}% / {risk_level(inv.risk_score)}']], [55*mm,119*mm])]
        story += [Paragraph('Risk assessment',styles['Heading2']),p('Risk score is the proportion of flows predicted malicious, not an estimate of incident impact. Thresholds: Low >0%, Medium 35%, High 60%, Critical 80%. Analyst verification is required.')]
        breakdown=inv.breakdown or {}; rows=[['Threat category','Flows','Share']]+[[k,str(v),f'{v/total:.1%}' if total else '0%'] for k,v in sorted(breakdown.items())]
        story += [Paragraph('Threat breakdown',styles['Heading2']),table(rows,[90*mm,40*mm,44*mm])]
        drawing=Drawing(480,160); maximum=max(breakdown.values(),default=1)
        for i,(label,count) in enumerate(sorted(breakdown.items())):
            y=143-i*19; drawing.add(String(0,y,label,fontSize=8)); drawing.add(Rect(100,y-2,300*count/maximum,10,fillColor=colors.HexColor('#009da8'),strokeColor=None)); drawing.add(String(410,y,str(count),fontSize=8))
        story += [Spacer(1,10),drawing,PageBreak(),Paragraph('Model and explanation context',styles['Heading2']),p(f'Current deployment: {predictor.model_name}. Version: {predictor.metadata.get("model_version","legacy")}. Synthetic-data research model; test performance is not proof of real-world cybersecurity effectiveness. Flow metadata cannot reliably identify SQL injection or XSS.')]
        sample=next((f for f in flows if f.features and f.prediction!='Normal Traffic'),next((f for f in flows if f.features),None))
        if sample:
            from ml.shap_analysis import explain_record
            try:
                result=explain_record(sample.features)
                story += [Paragraph('Individual flow explanation',styles['Heading2']),p(f'CSV row {sample.row} (zero-based). Stored prediction: {sample.prediction}. Recomputed current-model prediction: {result["prediction"]}; confidence {result["confidence"]:.1%}. SHAP units: {result["units"]}.')]
                rows=[['Network feature','Observed value','SHAP contribution']]+[[r['Feature'],f'{r["Value"]:.4g}' if r['Value'] is not None else 'Missing',f'{r["SHAP contribution"]:+.5f}'] for r in result['features'][:10]]
                story += [table(rows,[92*mm,40*mm,42*mm]),p(f'Baseline: {result["base_value"]:.5f}; explained model output: {result["output_value"]:.5f}. Positive contributions push towards the predicted category; negative contributions push away. SHAP attribution is not causal evidence.')]
            except (FileNotFoundError,ImportError,ValueError) as exc:
                story.append(p('Explanation unavailable: '+str(exc)))
        else: story.append(p('Legacy investigation: original feature measurements were not retained, so an individual SHAP explanation is unavailable.'))
        story += [Paragraph('Prediction record preview',styles['Heading2']),p(f'Showing up to 30 of {len(flows):,} retained records. Use the complete CSV export for all retained flows. Legacy cases may retain only a subset of uploaded records.'),table([['CSV row','Category','Confidence']]+[[f.row,f.prediction,f'{f.confidence:.1%}'] for f in flows[:30]],[30*mm,100*mm,44*mm])]
        def footer(canvas,doc):
            canvas.setFont('Helvetica',8); canvas.setFillColor(colors.HexColor('#64748b')); canvas.drawString(18*mm,12*mm,'ThreatPlatform | Research investigation'); canvas.drawRightString(A4[0]-18*mm,12*mm,f'Page {doc.page}')
        SimpleDocTemplate(buffer,pagesize=A4,leftMargin=18*mm,rightMargin=18*mm,topMargin=18*mm,bottomMargin=22*mm,title=f'ThreatPlatform Investigation {inv.id}').build(story,onFirstPage=footer,onLaterPages=footer)
        buffer.seek(0); return buffer

report_generator=ReportGenerator()
