import { ButtonItem, PanelSection, PanelSectionRow, ToggleField, SliderField } from "@decky/ui";
import { Fit, watchFit } from "./fit";
import { useState, useEffect, useRef } from "react";
import { callable } from "./decky";
import { getState, setState, State, useStore } from "./store";
import { ViewMode } from "./util";

type Status = NonNullable<State["air"]>;
const start = callable<[boolean,boolean,number], Status>("air_start");
const volume = callable<[number], number>("air_volume");
const status = callable<[], Status>("air_status");
const stop = callable<[], Status>("air_stop");
let serial = 0;
export async function stopAir() {
    ++serial;
    try { await stop(); } catch (err) { console.warn(err); }
}

export function AirPanel() {
    const { air, opacity, viewMode, trimBars, mirrorVolume } = useStore();
    const [audio, setAudio] = useState(true);
    const [direct, setDirect] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState("");
    async function change() {
        if (busy) return;
        const id = ++serial;
        setBusy(true);
        setError("");
        try {
            if (air) {
                await stop();
                if (id === serial) setState({ air: undefined, viewMode: ViewMode.Closed });
            } else {
                const result = await start(audio,direct,mirrorVolume);
                if (id !== serial) return;
                if (getState().viewMode !== ViewMode.Closed) { await stop(); return; }
                if (!result.running) setError(result.error);
                else setState({ air: result, viewMode: ViewMode.Picture, visible: true });
            }
        } catch (err) { setError(String(err)); }
        finally { setBusy(false); }
    }
    const adjustVolume = async (v:number) => {
        setState({mirrorVolume:v});
        try {
            await volume(v);
            setError("");
        } catch {
            setError("Could not change mirror volume. Try again.");
        }
    };
    const problem = error || air?.error;
    return <PanelSection title="iPhone · Screen Mirroring">
        {problem && <PanelSectionRow><div style={{fontSize:14,lineHeight:1.4,whiteSpace:"normal",overflowWrap:"anywhere",padding:"8px 0",color:"#ffc4af"}}>
            {problem}
        </div></PanelSectionRow>}
        <PanelSectionRow>
            <ButtonItem layout="below" disabled={busy}
                description={problem ? undefined : (air ? (air.live ? "Receiving video" :
                    "Control Center → Screen Mirroring → Couch Air") + " · Password " + air.code :
                    "Use the same local network. Run setup-receiver.sh once before starting.")}
                onClick={change}>{busy ? "Please wait…" : air ? (air.running ? "Stop receiver" : "Dismiss") : "Mirror iPhone"}</ButtonItem>
        </PanelSectionRow>
        {!air ? <>
        <PanelSectionRow><ToggleField label="Play iPhone audio" checked={audio} onChange={setAudio}/></PanelSectionRow>
        {audio && <PanelSectionRow><ToggleField label="Direct audio" description="Use the original receiver output if SteamOS playback fails." checked={direct} onChange={setDirect}/></PanelSectionRow>}
        </> :
        <>
        <PanelSectionRow><div style={{fontSize:14,padding:"6px 0"}}>{air.sound}</div></PanelSectionRow>
        {air.running && air.sound !== "Audio off" && !air.sound.startsWith("Direct volume unavailable") &&
            <PanelSectionRow><SliderField label="Mirror volume" min={0} max={100} step={5}
                showValue valueSuffix="%" value={mirrorVolume} resetValue={100}
                onChange={adjustVolume}/></PanelSectionRow>}
        <PanelSectionRow><ButtonItem layout="below" onClick={() => setState({viewMode: viewMode === ViewMode.Picture ? ViewMode.Expand : ViewMode.Picture})}>
            {viewMode === ViewMode.Picture ? "Expand" : "Back to PiP"}</ButtonItem></PanelSectionRow>
        <PanelSectionRow><ToggleField label="Trim black bars" checked={trimBars}
            onChange={(v:boolean)=>setState({trimBars:v})}/></PanelSectionRow>
        <PanelSectionRow><SliderField label="Opacity" min={30} max={100} step={5} showValue valueSuffix="%" value={Math.round(opacity*100)}
            onChange={(v:number)=>setState({opacity:v/100})}/></PanelSectionRow>
        </>}
    </PanelSection>;
}

export function AirPicture({bounds,fit,onFit}: {fit:Fit;onFit:(f:Fit)=>void;bounds:{x:number;y:number;width:number;height:number}}) {
    const { air, opacity, trimBars } = useStore();
    const image=useRef<HTMLImageElement>(null);
    const [retry,setRetry] = useState(0);
    const [failed,setFailed] = useState(false);
    useEffect(() => {
        let active = true;
        const timer = setInterval(async () => {
            try {
                const next = await status();
                const old = getState().air;
                if (active && old && (next.sound !== old.sound || next.live !== old.live || next.error !== old.error || next.running !== old.running))
                    setState({air:next});
            } catch { /* Decky may be reloading. */ }
        }, 1200);
        return () => { active=false; clearInterval(timer); };
    }, []);
    useEffect(()=>{
        if (!failed) return;
        const timer = setTimeout(()=>{ setRetry(n=>n+1); setFailed(false); },2500);
        return ()=>clearTimeout(timer);
    },[failed]);
    useEffect(()=>{
        const img=image.current;
        if(img && air?.live && !failed) return watchFit(img,trimBars,onFit);
        return undefined;
    },[air?.url,air?.live,retry,failed,trimBars,onFit]);
    if (!air) return null;
    return <div style={{position:"fixed",left:bounds.x,top:bounds.y,width:bounds.width,height:bounds.height,
        zIndex:2147483600,pointerEvents:"none",background:"#09141f",color:"white",borderRadius:8,
        display:"grid",placeItems:"center",overflow:"hidden",opacity,boxShadow:"0 3px 18px #0009"}}>
        {air.running && <img ref={image} crossOrigin="anonymous" key={retry} src={air.url} onError={()=>setFailed(true)}
            style={{position:"absolute",left:"50%",top:"50%",transform:"translate(-50%,-50%)",
                width:100/(1-2*fit.x)+"%",height:100/(1-2*fit.y)+"%",maxWidth:"none",maxHeight:"none",objectFit:"fill",visibility:air.live?"visible":"hidden"}}/>}
        {(!air.live || failed) && <div style={{position:"relative",textAlign:"center",fontSize:Math.max(11,bounds.width/22),padding:8}}>
            {air.error || (failed ? "Reconnecting video…" : <>Screen Mirroring → Couch Air<br/><b style={{fontSize:"1.6em",letterSpacing:3}}>{air.code}</b></>)}
        </div>}
    </div>;
}
