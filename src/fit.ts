// Insets are normalized fractions on each side of a centered image.
export type Fit = { ratio: number; x: number; y: number };
export const emptyFit: Fit = {ratio: 16/9, x: 0, y: 0};

export function measure(ctx:CanvasRenderingContext2D, img:HTMLImageElement, trim:boolean): Fit | null {
    const w=img.naturalWidth, h=img.naturalHeight;
    if (!w || !h) return null;
    const full={ratio:w/h,x:0,y:0};
    if (!trim) return full;
    const {width:W,height:H}=ctx.canvas;
    try {
        ctx.drawImage(img,0,0,W,H);
        const pixels=ctx.getImageData(0,0,W,H).data;
        let left=W, right=-1, top=H, bottom=-1, count=0;
        for(let y=0,i=0;y<H;y++) for(let x=0;x<W;x++,i+=4) {
            if(Math.max(pixels[i],pixels[i+1],pixels[i+2])<=19) continue;
            left=Math.min(left,x); right=Math.max(right,x);
            top=Math.min(top,y); bottom=Math.max(bottom,y);
            count++;
        }
        // A fade or a few icons on black give no reliable new boundaries.
        if(count<W*H*.012) return null;
        function border(a:number,b:number,len:number) {
            if(Math.abs(a-b)>len*.035 || Math.min(a,b)<len*.012) return 0;
            return Math.min(a,b)/len;
        }
        let x=border(left,W-1-right,W), y=border(top,H-1-bottom,H);
        // Only trim one axis. Don't zoom into a small centered object.
        if(x>=y) y=0; else x=0;
        const ratio=(w/h)*(1-2*x)/(1-2*y);
        return ratio<.4 || ratio>2.5 ? full : {ratio,x,y};
    } catch { return full; }
}

export function watchFit(img:HTMLImageElement,trim:boolean,apply:(fit:Fit)=>void) {
    const canvas=document.createElement("canvas");
    canvas.width=320; canvas.height=240;
    const ctx=canvas.getContext("2d",{willReadFrequently:true});
    let last:Fit|undefined, pending:Fit|undefined;
    let dims="";
    const same=(a:Fit|undefined,b:Fit)=>a && Math.abs(a.x-b.x)<.005 &&
        Math.abs(a.y-b.y)<.005 && Math.abs(a.ratio/b.ratio-1)<.012;
    const update=()=>{
        if (!ctx || !img.naturalHeight || !img.naturalWidth) return;
        const current=img.naturalWidth+"x"+img.naturalHeight;
        const fit=measure(ctx,img,trim) ?? (current!==dims ?
            {ratio:img.naturalWidth/img.naturalHeight,x:0,y:0}:null);
        if(!fit) { pending=undefined; return; }
        if(same(last,fit)) { pending=undefined; return; }
        // Dimension changes are explicit. Require two samples for inferred bars.
        if(current===dims && !same(pending,fit)) {pending=fit;return;}
        dims=current; last=fit; pending=undefined;
        apply(fit);
    };
    update();
    const timer=setInterval(update,180);
    return ()=>clearInterval(timer);
}

export function fittedSize(ratio:number, maxWidth:number, maxHeight:number, longEdge=Infinity) {
    const width=Math.min(maxWidth,maxHeight*ratio,longEdge,longEdge*ratio);
    return {width:Math.max(1,Math.round(width)),height:Math.max(1,Math.round(width/ratio))};
}
