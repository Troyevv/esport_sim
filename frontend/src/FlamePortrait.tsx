import { useEffect, useRef, useState } from "react";
import type { ClubKit } from "./GamePortrait";
import { serverURL } from "./session";
import { useGarment } from "./wardrobe";

export type Fit = Partial<Record<"collar" | "shoulders" | "height" | "tilt", number>>;
export const fitKeys = ["collar","shoulders","height","tilt"] as const;
export function isSynthetic(head?: string | null) {
  return !!head && (head.includes("/generated/") || head.startsWith("/api/portraits/flame/"));
}

export function SyntheticCredit({head}: {head?:string|null}) {
  if (!head?.startsWith("/api/portraits/flame/")) return <>Синтетический портрет · OpenAI ImageGen</>;
  return <>Условный портрет · <a href="https://flame.is.tue.mpg.de/" target="_blank" rel="noreferrer">FLAME 2023 Open · MPI</a> · <a href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noreferrer">CC BY 4.0</a></>;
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
  const ref = useRef<HTMLElement | null>(null);
  const [state,setState] = useState({url:"",error:""});
  const [retry,again] = useState(0);
  useEffect(()=>{
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let active = true;
    const load = async () => {
      try {
        const request=new URL(url);
        const box=ref.current?.getBoundingClientRect();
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
    if(ref.current)observer.observe(ref.current);
    return ()=>{active=false;observer.disconnect();controller.abort();clearTimeout(timer);};
  },[url,retry]);
  const label=name+" · условный портрет · "+(kit?.name || "нейтральная одежда");
  const ready=state.url===url && !state.error;
  const elementRef = (node: HTMLElement | null) => {ref.current=node;};
  const common = {ref:elementRef,"data-person":target.pathname.split("/").at(-2),"data-synthetic":"true","data-team":kit?.id || "",title:state.url===url && state.error || label};
  if (ready) return <img {...common} className="scene-avatar roster-photo game-portrait" src={url} alt={label}/>;
  return <span {...common} className="scene-avatar game-portrait flame-pending" aria-label={label}>{state.url===url && state.error ?
      <span>{name.slice(0,2).toUpperCase()}<small role="button" tabIndex={0} onClick={e=>{e.stopPropagation();again(n=>n+1);}} onKeyDown={e=>{if(e.key==="Enter" || e.key===" "){e.preventDefault();e.stopPropagation();again(n=>n+1);}}}>Повторить портрет</small></span> :
      <span>{name.slice(0,2).toUpperCase()}<small>Рендер</small></span>}</span>;
}
