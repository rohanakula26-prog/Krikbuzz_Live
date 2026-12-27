import {useEffect,useRef,useState} from 'react';
import {useParams} from 'react-router-dom';
import {Activity,BrainCircuit,Send,MessageCircle,Trophy,LockKeyhole,RefreshCw} from 'lucide-react';
import {api} from '../services/api';
import type {Ball} from '../types';

export function MatchCentre(){
 const {id='demo'}=useParams();const [balls,setBalls]=useState<Ball[]>([]);
 const [question,setQuestion]=useState('');const [answer,setAnswer]=useState('Ask about the current demo match.');
 const [tab,setTab]=useState('Commentary');const [chat,setChat]=useState<any[]>([]);
 const [message,setMessage]=useState('');const [bucket,setBucket]=useState('6-10');
 const [notice,setNotice]=useState('');const [scorecard,setScorecard]=useState<any>(null);
 const [leaderboard,setLeaderboard]=useState<any[]>([]);const [loggedIn,setLoggedIn]=useState(!!localStorage.getItem('krikbuzz_token'));
 const last=useRef(0);
 const runs=balls.reduce((s,b)=>s+b.runs+(b.extras||0),0);
 const wickets=balls.filter(b=>b.wicket).length;
 const legal=balls.filter(b=>!b.extra).length;
 useEffect(()=>{let alive=true;const load=async()=>{try{const data=await api.balls(id,last.current);if(alive&&data.length){setBalls(old=>[...old,...data]);last.current=data[data.length-1].seq;}}catch{}};
 load();const timer=setInterval(load,2500);let ws:WebSocket|undefined;
 if(id==='demo'){const base=import.meta.env.VITE_WS_URL||(location.protocol==='https:'?'wss://':'ws://')+location.hostname+':8000';ws=new WebSocket(`${base}/ws?matchId=demo&since=${last.current}`);ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.type==='ball'&&m.seq>last.current){last.current=m.seq;setBalls(old=>[...old,m.delivery]);}};ws.onclose=()=>{};}
 return()=>{alive=false;clearInterval(timer);ws?.close();};
 },[id]);
 useEffect(()=>{api.readChat(id).then(setChat).catch(()=>{});api.leaderboard(id).then(x=>setLeaderboard(x.leaderboard)).catch(()=>{});},[id]);
 useEffect(()=>{if(tab==='Scorecard')api.scorecard(id).then(setScorecard).catch(()=>{});if(tab==='Leaderboard')api.leaderboard(id).then(x=>setLeaderboard(x.leaderboard)).catch(()=>{});},[tab,id,balls.length]);
 const ask=async(e:any)=>{e.preventDefault();if(!question.trim())return;try{const r=await api.ask(id,question);setAnswer(r.answer);}catch(err:any){setAnswer(err.message||'Unable to reach assistant.');}};
 const sendChat=async(e:any)=>{e.preventDefault();if(!message.trim())return;try{await api.chat(id,message);setMessage('');setNotice('Message sent');setChat(await api.readChat(id));}catch(err:any){setNotice(err.message);}};
 const predict=async()=>{try{const r=await api.predict(id,bucket);setNotice(`Prediction saved for over ${r.over}.`);}catch(err:any){setNotice(err.message);}};
 return <main className="shell centre">
 <div className="crumb">HOME / MATCH CENTRE / {id.toUpperCase()}</div>
 <div className="centre-head"><div><span className="eyebrow"><Activity size={14}/> MATCH CENTRE</span><h1>KRIKBUZZ <em>DEMO</em></h1><p>Independent simulator. Not an official professional fixture.</p></div><span className="demo-pill">SIMULATED DATA</span></div>
 <div className="score-panel"><div className="score-teams"><div><span>NS</span><b>NORTH STRIKERS</b></div><strong>VS</strong><div><span>SS</span><b>SOUTH STARS</b></div></div><div className="big-score">{runs}<small> / {wickets}</small></div><p>{Math.floor(legal/6)}.{legal%6} overs · {balls.length} deliveries · auto-updates every 3 seconds</p></div>
 <div className="tabs">{['Commentary','Scorecard','Statistics','AI Analysis','Fan Chat','Predictions','Leaderboard'].map(t=><button className={tab===t?'selected':''} onClick={()=>setTab(t)} key={t}>{t}</button>)}</div>
 <div className="centre-columns"><section className="panel">
 <h2>{tab}</h2>
 {tab==='Commentary'&&<div className="ball-list">{balls.slice().reverse().map(b=><div className="ball-row" key={b.seq}><b>{b.over}.{b.ball}</b><span className={b.wicket?'wicket':''}>{b.commentary}</span><strong>{b.wicket?'W':b.runs+(b.extras||0)}</strong></div>)}{!balls.length&&<p className="muted">Waiting for the next demo delivery…</p>}</div>}
 {tab==='Scorecard'&&<>{scorecard?.batting?.map((p:any)=><div className="ball-row" key={p.player}><b>{p.player}</b><span>{p.balls} balls · {p.fours} fours · {p.sixes} sixes</span><strong>{p.runs}</strong></div>)}<p className="muted">Bowling figures</p>{scorecard?.bowling?.map((p:any)=><div className="ball-row" key={p.player}><b>{p.player}</b><span>{p.deliveries} deliveries</span><strong>{p.wickets} W</strong></div>)}{!scorecard&&<p className="muted">Loading scorecard…</p>}</>}
 {tab==='Statistics'&&<div className="stats-grid"><div><small>Total runs</small><b>{runs}</b></div><div><small>Wickets</small><b>{wickets}</b></div><div><small>Legal balls</small><b>{legal}</b></div><div><small>Run rate</small><b>{legal?(runs/(legal/6)).toFixed(2):'0.00'}</b></div></div>}
 {tab==='AI Analysis'&&<p className="muted">Live match facts are available in Ask Krikbuzz. Gemini-powered analysis requires a server-side GEMINI_API_KEY.</p>}
 {tab==='Fan Chat'&&<><div className="chat-list">{chat.map(m=><p key={m.id}><b>{m.username}</b> {m.message}</p>)}</div><form className="ask-form" onSubmit={sendChat}><input value={message} onChange={e=>setMessage(e.target.value)} placeholder="Share your match thoughts"/><button><Send size={17}/></button></form><p className="muted">Login required. Five messages per 10 seconds.</p></>}
 {tab==='Predictions'&&<div className="prediction-area"><p>Predict total runs in the next over. Predictions lock when the over starts.</p><div className="bucket-row">{['0-5','6-10','11+'].map(x=><button className={bucket===x?'chosen':''} key={x} onClick={()=>setBucket(x)}>{x}</button>)}</div><button className="btn primary" onClick={predict}><LockKeyhole size={15}/> Submit prediction</button><p className="muted">Sign in before submitting. One prediction per user per over.</p></div>}
 {tab==='Leaderboard'&&leaderboard.map((x,i)=><div className="ball-row" key={x.username}><b>#{i+1} {x.username}</b><span>{x.predictions} predictions</span><strong>{x.points} pts</strong></div>)}
 {notice&&<p className="notice">{notice}</p>}
 </section><aside className="panel ai-panel"><span className="eyebrow"><BrainCircuit size={14}/> CRICKET BRAIN</span><h2>Ask Krikbuzz</h2><p className="muted">Answers use the current demo match state.</p><div className="answer">{answer}</div><form onSubmit={ask}><input value={question} onChange={e=>setQuestion(e.target.value)} placeholder="Who is top scorer?"/><button aria-label="Ask"><Send size={17}/></button></form><div className="quick-asks"><button onClick={()=>setQuestion('What is the current score?')}>Current score</button><button onClick={()=>setQuestion('Who is the top scorer?')}>Top scorer</button><button onClick={()=>setQuestion('How many wickets?')}>Wickets</button></div></aside></div>
 </main>
}
