export const duration = 28;
function ease(t:number,start:number,end:number) {
  const u = Math.max(0,Math.min(1,(t-start)/(end-start)));
  return u*u*(3-2*u);
}
export function moment(seconds:number,index=0) {
  const t = ((seconds%duration)+duration)%duration;
  const delay = index*.035;
  const back = 1-ease(t,23.5+delay,26.6+delay);
  return {
    // Return along the same camera track so the last frame meets the first.
    close: 1-ease(t,.7,4.7)+ease(t,25,28),
    fill: ease(t,3.4,5.2)*(1-ease(t,24.5,27.8)),
    lampTravel: ease(t,.15,4.8)*(1-ease(t,25,28)),
    light: ease(t,0,3.5)*(1-ease(t,25,28)),
    boxes: ease(t,4.4,5.7)*(1-ease(t,9,10)),
    lift: ease(t,8+delay,11+delay)*back,
    groups: ease(t,12,13.7)*back,
    proof: ease(t,16.5,17.4)*(1-ease(t,23.5,24.1)),
    lock: ease(t,17.4,18.0)*back,
    camera: ease(t,3.2,9)*back,
    sweep: Math.sin(2*Math.PI*t/duration)
  };
}
