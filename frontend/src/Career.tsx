import { RosterAssignments } from "./RosterAssignments";
import { CareerViewTab } from "./CareerViewTab";
import { CompetitionMark, eventMark } from "./CompetitionMark";
import type { Directory as CompetitionDirectory } from "./CompetitionCenter";
import { CareerLinks } from "./CareerIdentity";
import { ManagerAttention } from "./ManagerAttention";
import { CareerRoster, type Decision } from "./careerData";
import { lazy, Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { Brand, Dialog, Glyph, Heading } from "./GameUI";
import { Avatar, LineupPortrait } from "./SceneIdentity";
import { type Frame } from "./session";
import {
  date,
  groupTitle,
  fixtureName, fixtureScore,
  position,
  useData,
  type Act,
  type Career,
  type Group,
  type Profile,
  type Scene,
  type Summary,
} from "./careerData";
import { Load, MatchReport, NewCareer, Saves } from "./CareerForms";

import { ScoutingCenter } from "./ScoutingCenter";
import { StaffOffice } from "./StaffOffice";
import { CareerMenu } from "./CareerMenu";


import { ApprovedShell } from "./approved/Shell";
import { Dashboard, Inbox, letters } from "./CareerHome";
import { useDirectoryView } from "./careerData";
import "./career.css";

const sections = [
  [
    "Карьера",
    [
      ["Кабинет", "home"],
      ["Входящие", "inbox"],
      ["Календарь", "calendar"],
      ["Соревнования","trophy"],
      ["Рейтинг VRS","users"],
    ],
  ],
  [
    "Моя команда",
    [
      ["Состав", "users"],
      ["Тренировочный центр", "calendar"],
      ["Тренерский штаб", "users"],
      ["Скаутский отдел", "search"],
      ["Тактики", "crosshair"],
      ["Организация", "building"],
    ],
  ],
  [
    "На сервере",
    [
      ["Матч-центр", "device-gamepad-2"],
      ["Архив матчей", "book"],
      ["Аналитика", "report-analytics"],
      ["База сцены", "book"],
    ],
  ],
] as const;
type Props = {
  frame: Frame;
  enabled: boolean;
  act: Act;
  screen: "menu" | "hub";
  go: (s: "menu" | "hub" | "lab" | "match") => void;
  database: (page?:"editor"|"exhibition"|"appearance") => void;
  board: () => void;
  prepareBoard:(map:string,side:"CT"|"T")=>void;
  settings: ReactNode;
  status: ReactNode;
  tool?: ReactNode;
  toolName?: string;
  leaveTool: () => void;
};
export default function CareerScreen(props: Props) {
  const { frame, act, screen, go, database, status, settings } = props;
  const res = useData<{ careers: Summary[]; active: Career | null }>(
    "/api/career",
    frame.calendarProgress ? -1 : frame.careerRevision,
  );
  const [create, setCreate] = useState(false);
  const enabled = props.enabled && res.revision === (frame.careerRevision || 0);
  if (res.error || !res.data) return <Load {...res} />;
  const c = res.data.active;
  if (create)
    return (
      <>
        <header className="menu-top">
          <Brand menu={() => setCreate(false)} />
          {status}
          {settings}
        </header>
        <div className="form-workspace">
          <NewCareer
            act={act}
            enabled={enabled}
            back={() => setCreate(false)}
            opened={() => {
              setCreate(false);
              go("hub");
            }}
          />
        </div>
      </>
    );
  const menu = (
      <CareerMenu
        embedded={!!c}
        current={c}
        careers={res.data.careers}
        create={() => setCreate(true)}
        resume={() => go("hub")}
        enabled={enabled}
        open={async (s) => {
          if (c?.id === s.id || (await act("career-open", { career: s.id })))
            go("hub");
        }}
        database={database}
        board={props.board}
        lab={async () => {
          if (!c || (await act("career-lab"))) go("lab");
        }}
        settings={
          settings
        }
      />
    );
  if (!c) return menu;
  return <Manager frontMenu={screen==="menu"?menu:null} key={c.id} {...props} c={c} enabled={enabled} pauseEnabled={props.enabled && frame.careerId===c.id} />;
}
const TrainingCenter = lazy(() => import("./TrainingCenter").then(v=>({default:v.TrainingCenter})));
const CompetitionCenter = lazy(() => import("./CompetitionCenter").then(v=>({default:v.CompetitionCenter})));
const Calendar = lazy(() => import("./CareerCalendar").then(v=>({default:v.Calendar})));
const Directory = lazy(() => import("./CareerScene").then(v=>({default:v.Directory})));
const EntityProfile = lazy(() => import("./CareerScene").then(v=>({default:v.EntityProfile})));
const Squad = lazy(() => import("./CareerScene").then(v=>({default:v.Squad})));
const Archive = lazy(() => import("./CareerArchive"));
const Prematch = lazy(() => import("./Prematch"));
type Route = { page: string; calendarDay?:string; calendarScope?:string; tab?: string; fixture?:string; profile?: Profile; edition?:string; entry?:Decision["action"]; jump?:number };
function Manager({
  frontMenu,
  pauseEnabled,
  c,
  frame,
  enabled,
  act,
  go,
  board,prepareBoard,
  settings,
  status,
  tool,
  toolName,
  leaveTool,
}: Props & { frontMenu:ReactNode; c: Career; pauseEnabled:boolean }) {
  const progress = frame.calendarProgress;
  const currentDate = progress?.date || c.date;
  const directory = useData<Scene>("/api/career/" + c.id + "/scene");
  const [route, setRoute] = useState<Route>({ page: "Кабинет" }),
    [drawer, setDrawer] = useState(false),
    [search, setSearch] = useState(false),
    [q, setQ] = useState("");
  const [day, setDay] = useState(c.date),
    [filter, setFilter] = useState("Основной состав"),
    [query, setQuery] = useState(""),
    [sort, setSort] = useState("-ovr");
  const [inboxId, setInboxId] = useState<string | null>(null);
  const readKey = "esport-sim/read/" + c.id;
  const [read, setRead] = useState<string[]>(() => {
    try {
      const v = JSON.parse(localStorage.getItem(readKey) || "[]");
      return Array.isArray(v) ? v.filter((s) => typeof s === "string") : [];
    } catch {
      return [];
    }
  });
  const [compact, setCompact] = useState(
      () => localStorage.getItem("esport-sim/compact") === "true",
    ),
    [motion, setMotion] = useState(
      () => localStorage.getItem("esport-sim/motion") !== "false",
    );
  const [decisions, setDecisions] = useState(false);
  const [quickResult, setQuickResult] = useState<string | null>(null);
  const completedQuick = quickResult && c.history.find(e => e.id === quickResult);
  const [decisionError, setDecisionError] = useState("");
  const required = c.attention.filter(row=>row.level==="required");
  const directMatch = required.length===1 && ["play","match"].includes(required[0].action);
  const directoryView = useDirectoryView();
  const historyStack = useRef<{route:Route; match:boolean}[]>([]);
  const scene = directory.data,
    box = letters(c),
    unread = box.filter((m) => !read.includes(m.id)).length;
  const next = c.queue.find(e => e.kind === "match" && (e.teams.includes(c.team) || e.id===c.watchFixture));
  const preparedFixture = route.fixture ? c.queue.find(e=>e.id===route.fixture) : next;
  const closeOverlays = () => {
    setDrawer(false);
    setSearch(false);
  };
  const to = (page: string, profile?: Profile, edition?:string, entry?:Decision["action"], fixture?:string) => {
    closeOverlays();
    if (tool) leaveTool();
    if (frontMenu) go("hub");
    historyStack.current.push({route:route.page==="Календарь" ? {...route,calendarDay:route.calendarDay ?? day} : route, match:toolName==="Матч-центр" && !!(frame.world.match || frame.world.series)});
    setRoute({ page, profile, edition, entry, fixture, jump: historyStack.current.length });
    window.scrollTo(0, 0);
  };
  const prepare = (id:string) => to("Матч-центр",undefined,undefined,undefined,id);
  const tournament = (id:string) => to("Соревнования",undefined,id);
  const open = (p: Profile) => to("Профиль", p);
  const back = () => {
    const previous = historyStack.current.pop();
    setRoute(previous?.route || { page: "Кабинет" });
    if (previous?.match && (frame.world.match || frame.world.series)) go("match");
    window.scrollTo(0, 0);
  };
  const calendar = (d: string) => {
    setDay(d);
    to("Календарь");
  };
  const showLetter = (id: string | null) => {
    setInboxId(id);
    if (id && !read.includes(id)) {
      const list = [...read, id];
      setRead(list);
      localStorage.setItem(readKey, JSON.stringify(list));
    }
    if (route.page !== "Входящие" || tool) to("Входящие");
  };
  const repair = async () => {
    setDecisionError("");
    await act("career-repair",{},setDecisionError);
  };
  const resolve = async (row: Decision) => {
    setDecisionError("");
    if (row.action === "repair") return repair();
    if (row.action === "retry") {
      await act("career-retry",{},setDecisionError);
      return;
    }
    setDecisions(false);
    if (row.action === "match" || row.action === "play") {
      if (row.action === "match" || await act("career-play",{},msg=>{setDecisionError(msg);setDecisions(true)})) {
        leaveTool();
        go("match");
      }
    } else if (row.action === "training") {setDay(row.due);to("Тренировочный центр",undefined,undefined,"training")}
    else if (row.edition) to("Соревнования",undefined,row.edition,row.action);
    else showLetter(null);
  };
  const quick = async () => {
    const fixture = c.queue[0];
    if (fixture && await act("career-quick", {fixture:fixture.id}, msg=>{setDecisionError(msg);setDecisions(true)})) {
      setDecisions(false);
      if (fixture.pcw) {setDay(fixture.date);to("Тренировочный центр",undefined,undefined,"training")}
      else setQuickResult(fixture.id);
    }
  };
  const advance = async () => {
    if (!enabled || progress) return;
    if (directMatch) await resolve(required[0]);
    else if (required.length) {setDecisionError("");setDecisions(true)}
    else await act("career-advance",{},msg=>{setDecisionError(msg);setDecisions(true)});
  };
  const nav = (page: string) => {
    closeOverlays();
    if (page === "Календарь") {
      calendar(c.date);
      return;
    }
    if (page === "Тактики") {
      if (frontMenu) go("hub");
      board();
      return;
    }
    if (page === "Матч-центр" && (frame.world.match || frame.world.series)) {
      void advance();
      return;
    }
    if (page === "Организация" && scene) {
      const org = scene.teams[c.team]?.organization;
      to(
        page,
        org
          ? { group: "organizations", id: org }
          : { group: "teams", id: c.team },
      );
      return;
    }
    to(page);
  };
  const active = toolName || (frontMenu ? "Главное меню" : route.page);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setDrawer(false);
        setQ("");
        setSearch((s) => !s);
      }
      if (e.key === "Escape") setDrawer(false);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  const breakpoint = !frontMenu ? "(max-width:700px)" : "(max-width:800px)";
  const [narrow, setNarrow] = useState(
    () => matchMedia(breakpoint).matches,
  );
  useEffect(() => {
    const m = matchMedia(breakpoint);
    const change = () => {
      setNarrow(m.matches);
      setDrawer(false);
    };
    setNarrow(m.matches);
    m.addEventListener("change", change);
    return () => m.removeEventListener("change", change);
  }, [breakpoint]);
  const menuButton = useRef<HTMLButtonElement>(null),
    side = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!drawer) return;
    const prev = document.activeElement as HTMLElement;
    side.current?.querySelector("button")?.focus();
    return () => prev?.focus();
  }, [drawer]);
  const navButton = (label: string, icon: string) => (
    <button
      aria-label={frontMenu && label==="База сцены"?"Справочник сцены":label}
      className={"nav-item " + (active === label ? "active" : "")}
      aria-current={active === label ? "page" : undefined}
      key={label}
      onClick={() => nav(label)}
    >
      <Glyph name={icon} />
      <span>{label}</span>
      {label === "Входящие" && unread > 0 && (
        <small className="nav-badge">{unread}</small>
      )}
    </button>
  );
  const searchTerm = q.trim().toLowerCase();
  const searchCompetitions = useData<CompetitionDirectory>(
    search && c.competitions && searchTerm ? "/api/career/"+c.id+"/competitions" : null,
    frame.careerRevision || 0
  );
  const editions = searchTerm && search ? (searchCompetitions.data?.editions || [])
    .filter(e => e.title.toLowerCase().includes(searchTerm)).slice(0, 6) : [];
  const fixtures = search && searchTerm ? [...c.queue, ...c.history.slice().reverse()]
    .filter(f => f.kind === "match" && !f.pcw && (f.teams.map(id=>c.teams[id]).join(" ")+" "+(f.title || "")+" "+f.date).toLowerCase().includes(searchTerm))
    .slice(0, 6) : [];
  const matches = search && searchTerm && scene
    ? (Object.keys(groupTitle) as Group[]).flatMap((g) =>
        Object.values(scene[g])
          .filter((r) =>
            (r.name + " " + ("realName" in r ? r.realName || "" : ""))
              .toLowerCase()
              .includes(searchTerm),
          )
          .sort((a,b) => Number(b.name.toLowerCase() === searchTerm) - Number(a.name.toLowerCase() === searchTerm))
          .slice(0, 6)
          .map((r) => ({ group: g, id: r.id, name: r.name, visual: r.visual })),
      )
    : [];
  const profileTitle = {players:"Профиль игрока", teams:"Профиль команды", organizations:"Организация", staff:"Профиль сотрудника"};
  const content = <CareerViewTab.Provider value={{tab:route.tab, select:tab=>setRoute(current=>({...current,tab}))}}><CareerLinks.Provider value={{scene, open, tournament}}>
          {progress && (
            <div className="cr-progress" role="status">
              Рассчитано встреч · {progress.done}
              <progress aria-label="Расчёт календаря до следующего решения" />
              <button className="btn" disabled={!pauseEnabled} onClick={()=>act("career-pause",{runId:progress.runId})}>Остановить расчёт</button>
            </div>
          )}
          {completedQuick && <Dialog title="Матч завершён" close={()=>setQuickResult(null)}><MatchReport careerId={c.id} event={completedQuick} teams={c.teams} close={()=>setQuickResult(null)}/></Dialog>}
          <ManagerAttention quick={quick} items={c.attention} open={decisions} close={()=>setDecisions(false)}
            enabled={enabled && !progress} resolve={resolve} repair={repair} error={decisionError}
            saves={()=>{setDecisions(false);to("Сохранения")}}/>
          <div key={active} className="screen-enter"><Suspense fallback={<p role="status">Загружаем раздел…</p>}>
            {(tool && <CareerRoster.Provider value={c.roster}>{tool}</CareerRoster.Provider>) || frontMenu ||
              (active === "Календарь" ? (
                <Calendar prepare={prepare} c={c} selected={route.calendarDay ?? day} filter={route.calendarScope ?? "club"}
                  select={calendarDay=>setRoute(prev=>({...prev,calendarDay}))} setFilter={calendarScope=>setRoute(prev=>({...prev,calendarScope}))} tournament={tournament} revision={frame.careerRevision||0} training={d=>{setDay(d);to("Тренировочный центр")}}/>
              ) : active === "Входящие" ? (
                <Inbox c={c} report={setQuickResult} prepare={prepare}
                  box={box}
                  read={read}
                  selected={box.find((m) => m.id === inboxId) || null}
                  select={showLetter}
                  calendar={calendar} tournament={tournament}
                />
              ) : active === "Сохранения" ? (
                <>
                  <Heading title="Сохранения" sub={c.club} />
                  <Saves {...{ act, c, enabled }} />
                </>
              ) : active === "Настройки" ? (
                <>
                  <Heading
                    title="Настройки"
                    sub="Отображение и домашний сервер"
                  />
                  <div className="surface panel-body settings-list"><h2>Отображение</h2>
                    <label>
                      <input
                        type="checkbox"
                        checked={compact}
                        onChange={(e) => {
                          setCompact(e.target.checked);
                          localStorage.setItem(
                            "esport-sim/compact",
                            String(e.target.checked),
                          );
                        }}
                      />
                      <span>Компактные таблицы<small>Уменьшить расстояние между строками</small></span>
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        checked={motion}
                        onChange={(e) => {
                          setMotion(e.target.checked);
                          localStorage.setItem(
                            "esport-sim/motion",
                            String(e.target.checked),
                          );
                        }}
                      />
                      <span>Анимации интерфейса<small>Переходы при открытии разделов и диалогов</small></span>
                    </label>
                    {settings}
                  </div>
                </>
              ) : !scene || directory.error ? (
                <Load {...directory} />
              ) : route.profile?.group === "staff" && c.office.people[route.profile.id] ? (
                <StaffOffice key={route.profile.id} {...{c,scene,act}} enabled={enabled && !frame.world.series && !frame.world.match} initial="Тренерский штаб" personId={route.profile.id}/>
              ) : active === "Тренировочный центр" ? (
                <TrainingCenter key={route.jump} {...{c,act}} reports={route.entry==="training"} initial={day} revision={frame.careerRevision||0} enabled={enabled && !progress && !frame.world.series && !frame.world.match}/>
              ) : active === "Скаутский отдел" ? (
                <ScoutingCenter {...{c,scene,act}} enabled={enabled && !progress && !frame.world.series && !frame.world.match} revision={frame.careerRevision||0} open={id=>open({group:"players",id})}/>
              ) : active === "Тренерский штаб" ? (
                <StaffOffice {...{c,scene,act}} enabled={enabled && !frame.world.series && !frame.world.match} initial={active}/>
              ) : route.profile ? (
                <EntityProfile
                  initialTab={route.profile.group==="players" && historyStack.current.at(-1)?.route.page==="Скаутский отдел" ? "Скаутинг" : undefined}
                  canTalk={!!frame.world.match?.room} navigate={nav} revision={frame.careerRevision||0} key={route.profile.group + route.profile.id}
                  {...{ profile: route.profile, scene, c, open, back }}
                />
              ) : active === "Организация" ? (
                <EntityProfile
                  {...{
                    profile: { group: "teams", id: c.team },
                    scene,
                    c,
                    open,
                    back,
                  }}
                />
              ) : active === "Состав" ? (<>
                <Squad
                  {...{
                    scene,
                    c,
                    open,
                    filter,
                    setFilter,
                    query,
                    setQuery,
                    sort,
                    setSort,
                  }}
                />
                <RosterAssignments {...{ c, act }} enabled={enabled && !progress && !frame.world.series && !frame.world.match} />
              </>) : active === "Соревнования" || active === "Рейтинг VRS" ? (
                <CompetitionCenter open={open} onEdition={id=>id?tournament(id):to("Соревнования")} prepare={prepare} key={(route.edition||"directory")+":"+route.jump} initialEdition={route.edition} initialEntry={route.entry==="entry" || route.entry==="calendar"} initialConflict={route.entry==="calendar"} {...{c,scene,act,enabled}} revision={frame.careerRevision||0} rankings={active==="Рейтинг VRS"}/>
              ) : active === "Архив матчей" || active === "Аналитика" ? (
                <Archive c={c} scene={scene} revision={frame.careerRevision || 0} analytics={active === "Аналитика"} />
              ) : active === "База сцены" ? (
                <Directory {...{ scene, open }} view={directoryView} />
              ) : active === "Матч-центр" ? (
                preparedFixture && !preparedFixture.pcw ? <Suspense fallback={<p role="status">Загружаем подготовку…</p>}>
                  <Prematch key={preparedFixture.id} {...{c,scene,calendar,tournament,prepareBoard,open}} revision={frame.careerRevision||0}
                    event={preparedFixture} play={enabled && directMatch && c.queue[0]?.id===preparedFixture.id ? ()=>void resolve(required[0]) : undefined}/></Suspense>
                  : <section className="surface panel-body"><h2>Матч-центр</h2><p>{preparedFixture ? "Подготовка к пракку доступна в тренировочном центре." : "В календаре пока нет ближайшей встречи."}</p>
                    <button onClick={()=>calendar(preparedFixture?.date || c.date)}>Открыть календарь</button></section>
              ) : (
                <Dashboard report={setQuickResult} quick={directMatch && required[0].action==="play" && enabled && !progress ? quick:undefined} {...{prepare,tournament,resolve}} revision={frame.careerRevision||0}
                  {...{
                    c,
                    scene,
                    box,
                    go: nav,
                    calendar,
                    open,
                    letter: showLetter,
                  }}
                />
              ))}</Suspense>
          </div>
  </CareerLinks.Provider></CareerViewTab.Provider>;
  return (
    <div
      className={
        (compact ? "density-compact " : "") + (motion ? "" : "reduced-motion")
      }
    >
      {!frontMenu ? <ApprovedShell c={c} section={tool?active:route.profile?profileTitle[route.profile.group]:route.edition?"Центр турнира":active==="Матч-центр"?"Подготовка к матчу":active} {...{active,nav,drawer,setDrawer,side,unread,advance,status}}
 small={narrow} action={directMatch?"В матч-центр":required.length?"Решения · "+required.length:"Продолжить"} day={currentDate}
 menu={()=>{closeOverlays();leaveTool();go("menu")}} team={()=>open({group:"teams",id:c.team})}
 disabled={!enabled || !!progress} search={()=>{setQ("");setSearch(true)}} decisions={()=>{setDecisionError("");setDecisions(true)}}>{content}</ApprovedShell> : <>
      {drawer && (
        <button
          className="responsive-overlay visible"
          aria-label="Закрыть навигацию"
          onClick={() => setDrawer(false)}
        />
      )}
      <aside
        className={"sidebar " + (drawer ? "mobile-open" : "")}
        ref={side}
        inert={narrow && !drawer}
        aria-hidden={narrow && !drawer}
        aria-label="Основная навигация"
      >
        <Brand
          menu={() => {
            closeOverlays();
            leaveTool();
            go("menu");
          }}
        />
        <button className="club-switch" onClick={() => nav("Организация")}>
          <Avatar name={c.club} {...c.visual} />
          <span>
            <strong>{c.club}</strong>
            <small>Сезон {c.date.slice(0, 4)}</small>
          </span>
          <Glyph name="chevron-down" />
        </button>
        <div className="side-scroll">
          {sections.map(([caption, items]) => (
            <div key={caption}>
              <div className="nav-caption">{caption}</div>
              <nav className="nav-list">
                {items.filter(([label])=>c.competitions || !["Соревнования","Рейтинг VRS"].includes(label)).map(([label, icon]) => navButton(label, icon))}
              </nav>
            </div>
          ))}
        </div>
        <div className="sidebar-bottom">
          <div className="row">
            <span className="manager-avatar">{c.character.slice(0, 1)}</span>
            <div className="manager-info">
              {c.character}
              <small>{position(c.mode)}</small>
            </div>
            <button
              className="icon-button"
              aria-label="Настройки"
              onClick={() => nav("Настройки")}
            >
              <Glyph name="settings" />
            </button>
          </div>
          <div className="sidebar-footer">
            {status}
            <button
              className="icon-button"
              aria-label="Сохранения"
              onClick={() => nav("Сохранения")}
            >
              <Glyph name="device-floppy" />
            </button>
          </div>
        </div>
      </aside>
      <div className="workspace" inert={narrow && drawer}>
        <header className="topbar">
          <div className="breadcrumbs">
            <button
              ref={menuButton}
              className="icon-button mobile-menu"
              aria-label="Открыть навигацию"
              aria-expanded={drawer}
              onClick={() => setDrawer(true)}
            >
              <Glyph name="menu" />
            </button>
            <span>{c.club}</span>
            <span>
              <Glyph name="chevron-right" />
            </span>
            <strong>{active}</strong>
          </div>
          <div className="top-actions">
            <button
              className="search-trigger"
              aria-label="Глобальный поиск"
              onClick={() => {
                setQ("");
                setSearch(true);
              }}
            >
              <Glyph name="search" />
              <span>Поиск в мире</span>
              <kbd className="shortcut">Ctrl K</kbd>
            </button>
            <div className="game-date cr-time">
              <time>{date(currentDate)}</time>
              <small>
                {new Date(currentDate + "T12:00:00Z").toLocaleDateString("ru", {
                  weekday: "long",
                  timeZone: "UTC",
                })}
              </small>
            </div>
            <button
              className="btn primary"
              disabled={!enabled || !!progress}
              onClick={advance}
            >
              {directMatch ? "В матч-центр" : required.length ? "Решения · " + required.length : "Продолжить"}
              <Glyph name="player-play" />
            </button>
          </div>
        </header>
        <div className="main-content" id="main-content">
{content}
        </div>
      </div>
      <nav className="pocket-nav" aria-label="Быстрая навигация" inert={drawer}>
        {[
          ["Кабинет","Кабинет","home"], ["Состав","Состав","users"], ["Матч-центр","Матч","player-play"],
          ...(c.competitions ? [["Соревнования","Турниры","trophy"]] : [])
        ].map(([page,title,icon])=><button key={page} aria-label={"Быстрый переход · "+title} aria-current={active===page?"page":undefined} onClick={()=>nav(page)}>
          <Glyph name={icon}/><span>{title}</span></button>)}
        <button aria-label="Все разделы" onClick={()=>setDrawer(true)}><Glyph name="menu"/><span>Ещё</span></button>
      </nav>
      </>}
      {search && (
        <Dialog title="Глобальный поиск" close={() => setSearch(false)}>
          <label className="search-box">
            <Glyph name="search" />
            <input
              autoFocus
              aria-label="Поиск по карьере" placeholder="Раздел, команда, игрок, турнир или матч"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter")
                  e.currentTarget
                    .closest("dialog")
                    ?.querySelector<HTMLButtonElement>(".search-result")
                    ?.click();
              }}
            />
          </label>
          <div className="search-results">
            {sections.flatMap(([, items]) =>
              items
                .filter(([s]) => s.toLowerCase().includes(q.toLowerCase()))
                .map(([s, i]) => (
                  <button
                    className="search-result"
                    key={s}
                    onClick={() => nav(s)}
                  >
                    <Glyph name={i} />
                    <span>
                      <strong>{s}</strong>
                      <small>Раздел карьеры</small>
                    </span>
                  </button>
                )),
            )}
            {matches.map((r) => (
              <button
                className="search-result"
                key={r.group + r.id}
                onClick={() => open(r)}
              >
                {r.group === "players" ? <LineupPortrait id={r.id} name={r.name} visual={r.visual}/> : <Avatar name={r.name} {...r.visual} />}
                <span>
                  <strong>{r.name}</strong>
                  <small>{groupTitle[r.group]}</small>
                </span>
              </button>
            ))}
            {editions.map(e => <button type="button" className="search-result" key={e.id} onClick={()=>tournament(e.id)}>
              <CompetitionMark mark={eventMark(e.id,e.organizer)} name={e.title} year={e.year} cycle={e.id} size={32}/>
              <span><strong>{e.title}</strong><small>Турнир · {date(e.start)} — {date(e.end)}</small></span>
            </button>)}
            {fixtures.map(f => <button type="button" className="search-result" key={f.id} onClick={()=>{
              if (fixtureScore(f)) { setSearch(false); setQuickResult(f.id); }
              else prepare(f.id);
            }}>
              <span className="search-fixture-marks" aria-hidden="true">{f.teams.map(id=>
                <Avatar key={id} name={c.teams[id] || id} {...scene?.teams[id]?.visual} club/>)}</span>
              <span><strong>{fixtureName(c,f)}</strong><small>{date(f.date)} · {fixtureScore(f) ? "Протокол · "+fixtureScore(f) : "Предматчевая подготовка"} · {f.title}</small></span>
            </button>)}
            {searchTerm && c.competitions && !searchCompetitions.data && <Load {...searchCompetitions}/>}
            {!scene && <Load {...directory} />}
            {scene &&
              !matches.length && !editions.length && !fixtures.length && (!c.competitions || !searchTerm || !!searchCompetitions.data) &&
              !sections.some(([, items]) =>
                items.some(([s]) => s.toLowerCase().includes(q.toLowerCase())),
              ) && <p className="empty-state">Совпадений нет. Попробуйте никнейм, название команды или турнира.</p>}
          </div>
        </Dialog>
      )}
    </div>
  );
}
