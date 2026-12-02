import { useEffect, useRef, useState } from "react";
import type { ClubKit } from "./GamePortrait";
import { serverURL } from "./session";
import { useGarment } from "./wardrobe";

export type Fit = Partial<Record<"collar" | "shoulders" | "height" | "tilt", number>>;
export const fitKeys = ["collar","shoulders","height","tilt"] as const;
export function isSynthetic(head?: string | null) {
  return !!head && (head.includes("/generated/") || head.startsWith("/api/portraits/flame/"));
}

export function FlamePortrait({head, name, kit, staff, fit}: {head:string;name:string;kit?:ClubKit|null;staff?:boolean;fit?:Fit}) {
  const personal = useGarment(kit?.id);
  const target = serverURL(head);
  if (kit) target.searchParams.set("team",kit.id);
  if (staff) target.searchParams.set("staff","true");
  if (fit) target.searchParams.set("fit",fitKeys.map(k=>fit[k] || 0).join(","));
  if (kit?.design) for(const [key,value] of Object.entries(kit.design)) target.searchParams.set(key,value);
  if (personal) target.searchParams.set("fabric",personal.sha256);
  const url = target.href;
  const ref = useRef<HTMLSpanElement>(null);
  const [state,setState] = useState({url:"",error:""});
  const [retry,again] = useState(0);
  useEffect(()=>{
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let active = true;
    const load = async () => {
      try {
        const request=new URL(url);
        const box=ref.current?.firstElementChild?.getBoundingClientRect();
        const profile=ref.current?.closest(".pf-heading, .kit-preview, .kit-comparison, .club-profile-hero, .ap-portrait-stage, .staff-profile");
        if(profile || box && Math.max(box.width,box.height)>=80)request.searchParams.set("focus","true");
        const response = await fetch(request,{method:"HEAD",signal:controller.signal,credentials:"include"});
        if (response.status===202) {
          timer=setTimeout(load,Number(response.headers.get("Retry-After") || 3)*1000);
        } else if (response.ok) {
          if(active)setState({url,error:""});
        } else {
          const info=await (await fetch(url,{signal:controller.signal,credentials:"include"})).json();
          throw Error(info.detail || "Портрет недоступен");
        }
      } catch(e) { if(active)setState({url,error:e instanceof Error?e.message:"Портрет недоступен"}); }
    };
    const observer = new IntersectionObserver(entries=>{
      if(entries.some(entry=>entry.isIntersecting)){observer.disconnect(); timer=setTimeout(load,160);}
    },{rootMargin:"80px"});
    if(ref.current?.firstElementChild)observer.observe(ref.current.firstElementChild);
    return ()=>{active=false;observer.disconnect();controller.abort();clearTimeout(timer);};
  },[url,retry]);
  const label=name+" · условный портрет · "+(kit?.name || "нейтральная одежда");
  const ready=state.url===url && !state.error;
  return <span ref={ref} className="flame-slot" data-synthetic="true" data-team={kit?.id || ""} title={state.url===url && state.error || label}>
    {ready ? <img className="scene-avatar roster-photo game-portrait" data-synthetic="true" data-team={kit?.id || ""} src={url} alt={label}/> :
    <span className="scene-avatar flame-pending" aria-label={label}>{state.url===url && state.error ?
      <button type="button" onClick={e=>{e.stopPropagation();setState({url:"",error:""});again(n=>n+1);}}>Повторить портрет</button> :
      <span>{name.slice(0,2).toUpperCase()}<small>Рендер</small></span>}</span>}
  </span>;
}
