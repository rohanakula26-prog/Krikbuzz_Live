import { ArrowUpRight, Radio } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { Match } from '../../types';
export function MatchCard({match:m}:{match:Match}){return <Link className="match-card" to={`/match/${m.id}`}><div className="card-top"><span className="live-tag"><i/>{m.is_demo?'DEMO':'MATCH'}</span><span>{m.status}</span></div><h3>{m.name}</h3><div className="teams"><div><b>{m.team_a}</b><small>Home</small></div><strong>VS</strong><div><b>{m.team_b}</b><small>Away</small></div></div><p className="score-line">{m.score||'Score details in match centre'}</p><div className="card-bottom"><span><Radio size={14}/> Open match centre</span><ArrowUpRight size={18}/></div></Link>}
