import { useEffect, useState } from 'react'
import { ArrowLeft, Calculator, FileText, History, Plus, RotateCcw, Save, Upload } from 'lucide-react'
import { api, day, empty, grade, message, nodes, pretty, timestamp } from './api'
import type { Analysis, Calc, Detail, Grade, Inputs, RuleNode, Rules } from './api'

type Tab = 'Simulador' | 'Avaliações' | 'Regras e plano' | 'Cenários'
const tabs: Tab[] = ['Simulador', 'Avaliações', 'Regras e plano', 'Cenários']

function GradeInput({ name, value, maximum, placeholder, update }: {
  name: string; value?: Grade; maximum: number; placeholder?: Grade; update: (value: string) => void
}) {
  const [text, setText] = useState(value == null ? '' : String(value).replace('.', ','))
  useEffect(() => setText(value == null ? '' : String(value).replace('.', ',')), [value])
  return <div className="grade-input">
    <input aria-label={name + ' — slider'} type="range" min="0" max={maximum} step="any"
      value={Number(value ?? placeholder ?? 0)} onChange={e => {
        const raw = Number(e.target.value)
        update(String(Math.min(maximum, Math.round(raw * 100) / 100)))
      }} />
    <input inputMode="decimal" autoComplete="off" aria-label={name}
      placeholder={placeholder == null ? '—' : grade(placeholder)} value={text}
      onChange={e => {
        const raw = e.target.value
        if (!/^\d*(?:[.,]\d*)?$/.test(raw)) return
        setText(raw)
        const normalized = raw.replace(',', '.')
        if (raw === '' || (/\d/.test(raw) && !/[.,]$/.test(raw) && Number(normalized) <= maximum)) update(normalized)
      }}
      onBlur={() => setText(value == null ? '' : String(value).replace('.', ','))} />
  </div>
}

function RuleTree({ node, detail, inputs, calc, update, manual, root = false }: {
  node: RuleNode; detail: Detail; inputs: Inputs; calc: Calc | null
  update: (kind: keyof Inputs, id: string, value: string) => void
  manual: (id: string, value?: Grade) => void; root?: boolean
}) {
  const children = node.children ?? []
  const official = detail.official[node.id]
  const fixed = detail.manual[node.id]
  const simulation = inputs.grades[node.id]
  const value = simulation ?? fixed ?? official
  const max = Number(node.maximum ?? 10)
  return <div className={root ? 'rule-tree' : 'tree-node'}>
    {!root && <div className="node-label">
      <div><strong>{node.name}</strong><small>{grade(Number(node.weight) * 100)}% {children.length ? 'no nível superior' : 'de peso'}</small></div>
      {!children.length && <span className={'pill ' + (simulation != null ? 'accent' : '')}>{simulation != null ? 'Simulada' : fixed != null ? 'Manual' : official != null ? detail.demo ? 'Nota de exemplo' : 'Oficial' : 'Não publicada'}</span>}
    </div>}
    {!children.length && <div className="node-controls">
      <GradeInput name={'Simular ' + node.name} value={simulation} placeholder={value} maximum={max} update={v => update('grades', node.id, v)} />
      <small>Impacto até {grade(calc?.impacts?.[node.id])} na média · Escala 0–{max}{official != null ? ' · Origem ' + grade(official) : ''}</small>
      <div className="actions">
        <button className="text-button" disabled={value == null} onClick={() => manual(node.id, value)}>Nota definitiva</button>
        {fixed != null && <button className="text-button" onClick={() => manual(node.id)}>Remover nota manual</button>}
      </div>
    </div>}
    {(node.bonus_limit != null || node.recovery) && <div className="extras">
      {node.bonus_limit != null && <div><label>Bônus · {node.name}</label><GradeInput name={'Bônus ' + node.name} value={inputs.bonuses[node.id]} maximum={Number(node.bonus_limit)} update={v => update('bonuses', node.id, v)} /></div>}
      {node.recovery && <div><label>Recuperação · {node.name}</label><GradeInput name={'Recuperação ' + node.name} value={inputs.recoveries[node.id]} maximum={max} update={v => update('recoveries', node.id, v)} /></div>}
    </div>}
    {children.length > 0 && <div className={root ? 'root-children' : 'nested-children'}>{children.map(child => <RuleTree key={child.id} {...{ node: child, detail, inputs, calc, update, manual }} />)}</div>}
  </div>
}

function RuleEditor({ detail, refresh, notify }: {
  detail: Detail; refresh: () => Promise<void>; notify: (text: string, error?: boolean) => void
}) {
  const current = detail.versions.at(-1)
  const [editor, setEditor] = useState<string | null>(null)
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [document, setDocument] = useState('')
  const [preview, setPreview] = useState<{ name: string; pages: Record<string, string> } | null>(null)
  const [file, setFile] = useState<File | null>(null)
  const [force, setForce] = useState(false)
  const [busy, setBusy] = useState(false)
  const blank: Rules = { root: { id: 'final', name: 'Média final', weight: 1, maximum: 10, children: [] }, passing: null, pending: ['Confirme os critérios de avaliação.'] }
  const base = '/courses/' + encodeURIComponent(detail.id)

  async function openDocument() {
    setBusy(true)
    try {
      setPreview(await api(base + '/documents?id=' + encodeURIComponent(document)))
    } catch (e) { notify(message(e), true) }
    finally { setBusy(false) }
  }

  async function analyze(fromFile: boolean) {
    setBusy(true)
    try {
      let result: Analysis
      if (fromFile && file) {
        const form = new FormData()
        form.append('file', file)
        result = await api(base + '/analyze/pdf?force=' + force, 'POST', form)
      } else {
        result = await api(base + '/analyze/canvas', 'POST', { id: document, force })
      }
      setAnalysis(result)
      setEditor(result.rules ? pretty(result.rules) : null)
      notify('Análise disponível para revisão.')
    } catch (e) { notify(message(e), true) }
    finally { setBusy(false) }
  }

  async function confirm() {
    if (!editor) return
    setBusy(true)
    try {
      const rules = JSON.parse(editor)
      await api(base + '/rules', 'POST', { rules, analysis_id: analysis?.rules ? analysis.id : null })
      setEditor(null); setAnalysis(null)
      await refresh()
      notify('Regra confirmada e adicionada ao histórico.')
    } catch (e) { notify(message(e), true) }
    finally { setBusy(false) }
  }

  return <div className="stack">
    <section className="surface panel">
      <div className="section-heading"><h2><FileText size={19} /> Plano e comunicados</h2></div>
      <div className="form-grid">
        <label>Documento no Canvas<select value={document} onChange={e => setDocument(e.target.value)}>
          <option value="">Selecione um documento</option>
          <optgroup label="Planos e materiais">{detail.documents.filter(d => d.kind !== 'announcement').map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</optgroup>
          <optgroup label="Comunicados">{detail.documents.filter(d => d.kind === 'announcement').map(d => <option key={d.id} value={d.id}>{d.name}{d.date ? ' · ' + day(d.date) : ''}</option>)}</optgroup>
        </select></label>
        <label>Plano em PDF<input type="file" accept=".pdf,application/pdf" onChange={e => setFile(e.target.files?.[0] ?? null)} /></label>
      </div>
      <label className="checkbox"><input type="checkbox" checked={force} onChange={e => setForce(e.target.checked)} /> Reanalisar mesmo com resultado em cache</label>
      <div className="actions"><button className="button" disabled={busy || !document} onClick={openDocument}>Ler documento</button>
        <button className="button" disabled={busy || !document} onClick={() => analyze(false)}>Analisar documento</button>
        <button className="button" disabled={busy || !file} onClick={() => analyze(true)}><Upload size={15} /> Analisar PDF</button>
        {busy && <span role="status">Processando…</span>}</div>
      {preview && <div className="analysis">
        <div className="section-heading"><h3>{preview.name}</h3><button className="text-button" onClick={() => setPreview(null)}>Fechar documento</button></div>
        {Object.entries(preview.pages).map(([location, content]) => <details key={location} open={Object.keys(preview.pages).length === 1}><summary>{location}</summary><pre className="document-text">{content}</pre></details>)}
      </div>}
    </section>
    <section className="surface panel">
      <div className="section-heading"><h2>Regras de avaliação</h2><span className="pill">{current ? 'Confirmadas' : 'Aguardando confirmação'}</span></div>
      {current && <p className="muted">Média mínima {grade(current.rules.passing)} · {current.source}</p>}
      {current?.rules.pending?.map((item, i) => <p className="warning" key={i}>{item}</p>)}
      {current?.rules.conditions?.map((item, i) => <p className="muted" key={i}>{item.text}</p>)}
      {current?.rules.evidence?.map((item, i) => <blockquote key={i}><strong>{item.rule} · {item.location}</strong><p>{item.excerpt}</p></blockquote>)}
      {current && <details><summary>Estrutura confirmada</summary><pre>{pretty(current.rules)}</pre></details>}
      <div className="actions">
        <button className="button" onClick={() => { setAnalysis(null); setEditor(pretty(current?.rules ?? blank)) }}>Editar regras</button>
        {detail.candidate && <button className="button" onClick={() => { setAnalysis(null); setEditor(pretty(detail.candidate)) }}>Revisar configuração do Canvas</button>}
      </div>
      {analysis && <div className="analysis">
        <h3>Sugestão · {analysis.source}</h3>
        <p className="muted">{timestamp(analysis.at)}</p>
        {analysis.pending.map((item, i) => <p key={i} className="warning">{item}</p>)}
        {analysis.previous && <details open><summary>Comparar versões</summary><div className="form-grid"><div><h3>Regra anterior</h3><pre>{pretty(analysis.previous)}</pre></div><div><h3>Regra sugerida</h3><pre>{pretty(analysis.rules)}</pre></div></div></details>}
        {analysis.rules?.evidence?.map((item, i) => <blockquote key={i}><strong>{item.rule} · {item.location}</strong><p>{item.excerpt}</p></blockquote>)}
      </div>}
      {editor !== null && <div className="editor">
        <label>Estrutura da regra em JSON<textarea rows={16} value={editor} onChange={e => setEditor(e.target.value)} spellCheck={false} /></label>
        <p className="muted small">Os pesos de avaliações no mesmo nível devem somar 1. Use o identificador Canvas exibido em Avaliações no campo <code>canvas_id</code>.</p>
        <div className="actions"><button className="button primary" onClick={confirm} disabled={busy}>Confirmar e aplicar regra</button><button className="button" onClick={() => { setEditor(null); setAnalysis(null) }}>Cancelar revisão</button></div>
      </div>}
    </section>
    <section className="surface panel"><div className="section-heading"><h2><History size={19} /> Histórico de versões</h2></div>
      {detail.versions.length ? [...detail.versions].reverse().map((version, i) => <details key={version.at + i}><summary>{timestamp(version.at)} · {version.source}</summary><pre>{pretty(version.rules)}</pre></details>) : <p className="muted">Nenhuma versão confirmada.</p>}
    </section>
  </div>
}

export function CoursePage({ id, changed }: { id: string; changed: () => Promise<void> }) {
  const base = '/courses/' + encodeURIComponent(id)
  const [detail, setDetail] = useState<Detail | null>(null)
  const [calc, setCalc] = useState<Calc | null>(null)
  const [inputs, setInputs] = useState(empty)
  const [tab, setTab] = useState<Tab>('Simulador')
  const [target, setTarget] = useState('')
  const [goal, setGoal] = useState('')
  const [scenarioName, setScenarioName] = useState('')
  const [feedback, setFeedback] = useState({ text: '', error: false })
  const notify = (text: string, error = false) => setFeedback({ text, error })
  const refresh = async () => setDetail(await api<Detail>(base))
  useEffect(() => { refresh().catch(e => notify(message(e), true)) }, [base])
  const rules = detail?.versions.at(-1)?.rules
  useEffect(() => {
    if (!rules) return
    let current = true
    const timer = window.setTimeout(() => {
      api<Calc>(base + '/calculate', 'POST', {
        inputs, target: target || null, goal: target ? goal.replace(',', '.') || rules.passing || null : null,
      }).then(value => { if (current) setCalc(value) })
        .catch(e => { if (current) { setCalc(null); notify(message(e), true) } })
    }, 110)
    return () => { current = false; clearTimeout(timer) }
  }, [base, detail, rules, inputs, target, goal])

  function update(kind: keyof Inputs, id: string, value: string) {
    setInputs(old => {
      const values = { ...old[kind] }
      if (value === '') delete values[id]
      else values[id] = value
      return { ...old, [kind]: values }
    })
  }

  async function saveManual(id: string, value?: Grade) {
    if (!detail) return
    const grades = { ...detail.manual }
    if (value == null) delete grades[id]
    else grades[id] = value
    try {
      await api(base + '/manual', 'PUT', { ...empty(), grades })
      update('grades', id, '')
      await refresh(); await changed()
      notify(value == null ? 'Nota manual removida.' : 'Nota definitiva salva neste simulador.')
    } catch (e) { notify(message(e), true) }
  }

  async function saveScenario() {
    if (!scenarioName.trim()) return
    try {
      await api(base + '/scenarios', 'POST', { name: scenarioName.trim(), inputs })
      setScenarioName('')
      await refresh(); await changed()
      notify('Cenário salvo.')
    } catch (e) { notify(message(e), true) }
  }

  async function removeScenario(id: string) {
    try {
      await api(base + '/scenarios/' + id, 'DELETE')
      await refresh(); await changed()
      notify('Cenário removido.')
    } catch (e) { notify(message(e), true) }
  }

  async function restore() {
    try {
      await api(base + '/manual', 'PUT', empty())
      setInputs(empty()); setTarget('')
      await refresh(); await changed()
      notify('Notas de origem restauradas.')
    } catch (e) { notify(message(e), true) }
  }

  if (!detail) return <p role={feedback.error ? 'alert' : 'status'}>{feedback.text || 'Carregando disciplina…'}</p>
  const leaves = rules ? nodes(rules.root).filter(node => !node.children?.length) : []
  return <>
    <a className="back" href="#/"><ArrowLeft size={15} /> Visão geral</a>
    <div className="intro"><div className="eyebrow"><span className="dot" />{detail.demo ? 'DISCIPLINA DEMONSTRATIVA' : 'DISCIPLINA DO CANVAS'}</div><h1>{detail.name}<span className="period">.</span></h1><p>{detail.pending} avaliação(ões) pendente(s) · Média mínima {grade(rules?.passing)}</p></div>
    <nav className="tabs" aria-label="Disciplina">{tabs.map(item => <button key={item} aria-pressed={tab === item} onClick={() => { setTab(item); notify('') }}>{item}</button>)}</nav>
    {feedback.text && <div className={'feedback ' + (feedback.error ? 'error' : '')} role={feedback.error ? 'alert' : 'status'}>{feedback.text}<button aria-label="Fechar aviso" onClick={() => notify('')}>×</button></div>}
    {tab === 'Simulador' && (rules ? <>
      <div className="metrics course-metrics">
        {[['Média parcial', detail.calc?.partial], ['Média projetada', calc?.projected], ['Pontos acumulados', calc?.accumulated], ['Menor possível', calc?.min], ['Maior possível', calc?.max]].map(([label, value]) => <div className="metric" key={label}><span>{label}</span><strong>{grade(value)}</strong></div>)}
      </div>
      <p className="muted small">A média parcial divide os pontos conhecidos pelo peso conhecido em cada nível, usando notas de origem e manuais. A média projetada aparece com todas as notas preenchidas. Os extremos usam 0 e a pontuação máxima nas avaliações restantes, mantendo os bônus e recuperações informados.</p>
      <p className="projection" aria-live="polite">{calc?.status}</p>
      <div className="sim-grid">
        <section className="surface panel">
          <div className="section-heading"><h2>Avaliações e notas</h2><button className="text-button" onClick={() => { setInputs(empty()); setTarget(''); notify('Simulação limpa.') }}><RotateCcw size={14} /> Limpar simulação</button></div>
          <RuleTree node={rules.root} detail={detail} inputs={inputs} calc={calc} update={update} manual={saveManual} root />
          <div className="actions"><button className="button" onClick={restore}>Restaurar notas de origem</button></div>
        </section>
        <div className="stack">
          <section className="surface panel">
            <div className="section-heading"><h2><Calculator size={18} /> Calculadora reversa</h2></div>
            <label>Avaliação<select value={target} onChange={e => setTarget(e.target.value)}><option value="">Selecione uma avaliação</option>{leaves.map(node => <option value={node.id} key={node.id}>{node.name}{detail.official[node.id] == null ? ' · pendente' : ''}</option>)}</select></label>
            <label>Meta de média<input inputMode="decimal" placeholder={grade(rules.passing)} value={goal} onChange={e => { if (/^\d*(?:[.,]\d*)?$/.test(e.target.value)) setGoal(e.target.value) }} /></label>
            <p className="muted small">As demais notas pendentes entram como zero apenas para encontrar a nota que garante a meta nesse cenário.</p>
            {calc?.reverse && <div className="reverse-result" role="status">{calc.reverse.needed != null ? <>Nota necessária <strong>{grade(calc.reverse.needed)}</strong></> : calc.reverse.possible ? 'A meta depende de outras notas pendentes. Simule-as primeiro.' : 'A meta é matematicamente inalcançável com as notas informadas.'}</div>}
          </section>
          <section className="surface panel"><h2>Salvar cenário</h2><label>Nome do cenário<input value={scenarioName} maxLength={100} onChange={e => setScenarioName(e.target.value)} /></label><button className="button primary" disabled={!scenarioName.trim()} onClick={saveScenario}><Save size={15} /> Salvar</button></section>
        </div>
      </div>
    </> : <div className="surface empty"><FileText size={24} /><p>Confirme as regras para gerar o simulador.</p><button className="button primary" onClick={() => setTab('Regras e plano')}>Revisar regras</button></div>)}
    {tab === 'Avaliações' && <section className="surface panel">
      <h2>{detail.demo ? 'Notas de exemplo' : 'Notas importadas'}</h2>
      <div className="table-scroll"><table><thead><tr><th>Avaliação</th><th>Nota</th><th>Máximo</th><th>Prazo</th><th>ID</th></tr></thead>
        <tbody>{detail.assignments.map(a => <tr key={a.id}><td>{a.name}{a.omitted ? ' · fora da média' : ''}</td><td>{a.grade === null ? 'Não publicada' : grade(a.grade)}</td><td>{grade(a.maximum)}</td><td>{day(a.due)}</td><td>{a.id}</td></tr>)}</tbody></table></div>
      {detail.outcomes.filter(Boolean).length > 0 && <p>Resultados de aprendizagem · {detail.outcomes.filter(Boolean).join(', ')}</p>}
      {detail.groups.length > 0 && <p>Grupos · {detail.groups.map(g => g.name + ' (' + grade(g.weight) + '%)').join(', ')}</p>}
      {detail.modules.length > 0 && <p>Módulos · {detail.modules.join(', ')}</p>}
      {Object.entries(detail.issues).map(([label, issue]) => <p className="warning" key={label}>{label} · {issue}</p>)}
    </section>}
    {tab === 'Regras e plano' && <RuleEditor detail={detail} refresh={async () => { setInputs(empty()); setTarget(''); await refresh(); await changed() }} notify={notify} />}
    {tab === 'Cenários' && <section className="surface panel"><div className="section-heading"><h2>Cenários salvos</h2><button className="button" onClick={() => { setInputs(empty()); setTab('Simulador') }}><Plus size={15} /> Novo cenário</button></div>
      {detail.scenarios.length ? detail.scenarios.map(s => <div className="scenario-row" key={s.id}><div><strong>{s.name}</strong><small>{timestamp(s.at)}</small></div><div className="actions"><button className="button" onClick={() => { setInputs(s.inputs); setTab('Simulador'); notify('Cenário carregado.') }}>Carregar</button><button className="text-button" onClick={() => removeScenario(s.id)}>Remover</button></div></div>) : <p className="muted">Nenhum cenário salvo para esta disciplina.</p>}
    </section>}
  </>
}
