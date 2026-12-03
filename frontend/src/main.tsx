import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ArrowDownRight, ArrowRight, BookOpen, CalendarDays, CircleHelp, GraduationCap, LayoutDashboard, Moon, RefreshCw, Settings2, Sun, TriangleAlert } from 'lucide-react'
import { api, day, grade, message, timestamp } from './api'
import type { Course, Settings, Sync } from './api'
import { CoursePage } from './course'
import { SettingsPage } from './settings'
import './style.css'

const path = () => decodeURIComponent(location.hash.slice(1) || '/')
const courseLink = (id: string) => '#/curso/' + encodeURIComponent(id)

function Dashboard({ courses, sync, demo, setDemo }: {
  courses: Course[]; sync: Sync | null; demo: boolean; setDemo: (demo: boolean) => void
}) {
  const visible = courses.filter(course => course.demo === demo)
  const today = new Date().toLocaleDateString('sv-SE')
  const upcoming = visible.flatMap(course => course.assignments
    .filter(item => item.due && item.due.slice(0, 10) >= today && item.grade === null && !item.omitted)
    .map(item => ({ ...item, course }))).sort((a, b) => (a.due ?? '').localeCompare(b.due ?? ''))
  const attention = visible.filter(course => course.attention || (course.calc?.partial != null && course.calc.status !== 'Aprovação projetada' && upcoming.some(item => item.course === course && (Date.parse(item.due ?? '') - Date.now()) / 86400000 <= 3)))
  return <>
    <div className="intro">
      <div className="eyebrow"><span className="dot" /> ACOMPANHAMENTO ACADÊMICO</div>
      <h1>Visão geral<span className="period">.</span></h1>
      <p>Acompanhe suas disciplinas e simule os próximos resultados.</p>
    </div>
    <div className="dashboard-controls">
      <div className="segmented" aria-label="Origem dos dados">
        <button aria-pressed={demo} onClick={() => setDemo(true)}>Demonstração</button>
        <button aria-pressed={!demo} onClick={() => setDemo(false)}>Canvas</button>
      </div>
      <span className="muted small">{demo ? 'Dados fictícios para explorar o simulador' : sync ? 'Última sincronização · ' + timestamp(sync.at) : 'Nenhuma sincronização realizada'}</span>
    </div>
    <div className="metrics">
      {[
        { label: 'Disciplinas', val: visible.length, Icon: BookOpen },
        { label: 'Avaliações pendentes', val: visible.reduce((n, c) => n + c.pending, 0), Icon: CalendarDays },
        { label: 'Precisam de atenção', val: attention.length, Icon: TriangleAlert },
      ].map(({ label, val, Icon }) => <div className="metric" key={label}><span><Icon size={16} />{label}</span><strong>{val}</strong></div>)}
    </div>
    <div className="dashboard-grid">
      <section>
        <div className="section-heading"><h2>Disciplinas</h2><span className="muted small">{visible.length} {visible.length === 1 ? 'disciplina' : 'disciplinas'}</span></div>
        <div className="course-list">
          {visible.map((course, i) => <a className="course-card" href={courseLink(course.id)} key={course.id}>
            <div className={'course-icon tone-' + String(i % 3)}><BookOpen size={20} /></div>
            <div className="course-title"><strong>{course.name}</strong><span>{course.pending} {course.pending === 1 ? 'avaliação pendente' : 'avaliações pendentes'}{attention.includes(course) ? ' · Requer atenção' : ''}</span></div>
            <div className="course-grade"><small>MÉDIA PARCIAL</small><b>{grade(course.calc?.partial)}</b>{course.projected != null && <small>Projetada {grade(course.projected)}</small>}</div>
            <ArrowRight size={17} className="course-arrow" />
          </a>)}
          {!visible.length && <div className="surface empty"><BookOpen size={22} /><p>Nenhuma disciplina importada.</p><a href="#/configuracoes">Configurar integração</a></div>}
        </div>
      </section>
      <section>
        <div className="section-heading"><h2>Próximas avaliações</h2><ArrowDownRight size={18} /></div>
        <div className="surface agenda">
          {upcoming.length ? upcoming.map(item => <a href={courseLink(item.course.id)} key={item.course.id + item.id} className="agenda-row">
            <span className="date">{day(item.due)}</span><span><strong>{item.name}</strong><small>{item.course.name}</small></span>
          </a>) : <div className="empty"><CalendarDays size={20} /><p>Nenhuma avaliação com prazo futuro.</p></div>}
        </div>
      </section>
    </div>
  </>
}

function App() {
  const [route, setRoute] = useState(path)
  const [theme, setTheme] = useState(() => localStorage.getItem('academic-theme') ?? 'light')
  const [demo, setDemo] = useState(true)
  const [courses, setCourses] = useState<Course[]>([])
  const [sync, setSync] = useState<Sync | null>(null)
  const [settings, setSettings] = useState<Settings | null>(null)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const refresh = async () => {
    const list = await api<{ courses: Course[]; last_sync: Sync | null }>('/courses')
    setCourses(list.courses)
    setSync(list.last_sync)
  }
  const refreshSettings = async () => setSettings(await api<Settings>('/settings'))
  useEffect(() => {
    const change = () => { setRoute(path()); window.scrollTo(0, 0) }
    window.addEventListener('hashchange', change)
    refresh().catch(e => setError(message(e))).finally(() => setLoading(false))
    refreshSettings().catch(e => setError(message(e)))
    return () => window.removeEventListener('hashchange', change)
  }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('academic-theme', theme)
  }, [theme])
  useEffect(() => { document.title = settings?.name || 'Simulador Acadêmico' }, [settings?.name])

  async function synchronize() {
    setError(''); setNotice(''); setBusy(true)
    try {
      const result = await api<Sync>('/sync', 'POST')
      await refresh()
      setDemo(false)
      setNotice(result.count + ' disciplina(s) sincronizada(s).' + (result.warnings ? ' ' + result.warnings + ' recurso(s) com restrições. Consulte as disciplinas.' : ''))
    } catch (e) { setError(message(e)) }
    finally { setBusy(false) }
  }

  const course = route.startsWith('/curso/') ? route.slice(7) : null
  const inSettings = route === '/configuracoes'
  const name = settings?.name || 'Simulador Acadêmico'
  return <div className="shell">
    <aside className="sidebar">
      <a className="brand" href="#/" aria-label={name}><span className="brand-icon"><GraduationCap size={23} /></span><span>{name}</span></a>
      <nav aria-label="Principal">
        <a href="#/" aria-current={!inSettings && !course ? 'page' : undefined}><LayoutDashboard size={17} /> Visão geral</a>
        <a href="#/configuracoes" aria-current={inSettings ? 'page' : undefined}><Settings2 size={17} /> Configurações</a>
      </nav>
      <div className="sidebar-foot"><CircleHelp size={16} /><span>Ambiente local</span></div>
    </aside>
    <div className="workspace">
      <header className="topbar">
        <span>{inSettings ? 'Preferências' : course ? <a href="#/">Disciplinas</a> : 'Meu semestre'}</span>
        <div>
          <button className="icon-button" aria-label={theme === 'dark' ? 'Ativar modo claro' : 'Ativar modo escuro'} onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}>{theme === 'dark' ? <Sun size={17} /> : <Moon size={17} />}</button>
          <button className="button primary" onClick={synchronize} disabled={busy}><RefreshCw className={busy ? 'spin' : ''} size={15} />{busy ? 'Sincronizando…' : 'Sincronizar Canvas'}</button>
        </div>
      </header>
      <main>
        {error && <div className="feedback error" role="alert">{error}<button aria-label="Fechar aviso" onClick={() => setError('')}>×</button></div>}
        {notice && <div className="feedback" role="status">{notice}<button aria-label="Fechar aviso" onClick={() => setNotice('')}>×</button></div>}
        {inSettings ? <SettingsPage settings={settings} changed={refreshSettings} refresh={refresh} theme={theme} setTheme={setTheme} sync={sync} />
          : course ? <CoursePage key={course} id={course} changed={refresh} />
          : loading ? <p role="status">Carregando disciplinas…</p> : <Dashboard courses={courses} sync={sync} demo={demo} setDemo={setDemo} />}
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
