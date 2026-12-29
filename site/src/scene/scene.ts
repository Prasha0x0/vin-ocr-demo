import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import plateUrl from '../data/plate.jpg?url';
import normalUrl from '../data/relief.webp?url';
import answer from '../data/answer.json';
import { calculate } from '../data/specimen';
import { moment } from './timeline';

const loader = new THREE.TextureLoader();
export async function loadData(){
  const [face, normal] = await Promise.all([plateUrl,normalUrl].map(url=>loader.loadAsync(url)));
  face.colorSpace = THREE.SRGBColorSpace;
  return {face,normal};
}
export function createScene(canvas:HTMLCanvasElement,{face,normal}:Awaited<ReturnType<typeof loadData>>) {
  const renderer = new THREE.WebGLRenderer({canvas,antialias:true});
  renderer.setClearColor(0x171e20);
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(32,1,.1,80);
  const room = new RoomEnvironment();
  const generator = new THREE.PMREMGenerator(renderer);
  const reflections = generator.fromScene(room,.03);
  scene.environment = reflections.texture;
  scene.environmentIntensity = .76;
  room.dispose(); generator.dispose();
  const assembly = new THREE.Group();
  scene.add(assembly);
  const alloy = new THREE.MeshStandardMaterial({color:0xa8acad,roughness:.27,metalness:.93});
  const shell = new THREE.Mesh(new RoundedBoxGeometry(8.06,3.36,.14,3,.06),alloy);
  assembly.add(shell);
  const surface = new THREE.MeshStandardMaterial({map:face,normalMap:normal,roughness:.41,metalness:.74});
  surface.normalScale.set(1.18,1.18);
  const plate = new THREE.Mesh(new THREE.PlaneGeometry(8,3.3),surface);
  plate.position.z=.073; assembly.add(plate);
  // A cast backing shows just below the rolled lip.
  const backing = new THREE.Mesh(new RoundedBoxGeometry(8.25,3.52,.22,3,.1),
    new THREE.MeshStandardMaterial({color:0x262b2c,roughness:.65,metalness:.58}));
  backing.position.set(.018,-.025,-.17); assembly.add(backing);
  // Four domed, punched rivets meet the circles in the saved image.
  for(const x of [-3.735,3.735]) for(const y of [-1.405,1.405]){
    const head=new THREE.Mesh(new THREE.SphereGeometry(.106,24,10),alloy);
    head.scale.z=.48;head.position.set(x,y,.073);assembly.add(head);
    const punch=new THREE.Mesh(new THREE.CircleGeometry(.017,12),new THREE.MeshBasicMaterial({color:0x3a3936}));
    punch.position.set(x,y,.125);assembly.add(punch);
  }
  const lamp = new THREE.DirectionalLight(0xffeccd,2.8);
  const rim = new THREE.DirectionalLight(0xe1efff,1.3);
  rim.position.set(0,-5,2); scene.add(lamp,rim);
  // A small moving source puts a travelling, grazing reflection on the raised edges.
  const grazing = new THREE.PointLight(0xffe1b6,32,16,2);
  scene.add(grazing);
  const proof=calculate(answer.text)!;
  const textures:THREE.Texture[]=[face,normal];
  const glyphs = [...answer.text].map((_,i)=>{
    const x=143+i*82;
    const maps=[face,normal].map(t=>{
      const copy=t.clone();
      copy.offset.set((x-40)/1600,1-365/660);copy.repeat.set(80/1600,126/660);
      textures.push(copy);return copy;
    });
    const tile=new THREE.Mesh(new THREE.BoxGeometry(.4,.63,.10),[
      alloy,alloy,alloy,alloy,new THREE.MeshStandardMaterial({map:maps[0],normalMap:maps[1],metalness:.47,roughness:.43}),alloy
    ]);
    assembly.add(tile);return tile;
  });
  const outlines = answer.items.map(item=>{
    const pts=item.box.map(([x,y])=>new THREE.Vector3(x/200-4,1.65-y/200,0));
    const outline=new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(pts),
      new THREE.LineBasicMaterial({color:0x274351,transparent:true}));
    assembly.add(outline);return outline;
  });
  function label(copy:string,w:number,h:number,colour='#efe8d7'){
    const c=document.createElement('canvas');c.width=1024;c.height=128;
    const ctx=c.getContext('2d')!;
    ctx.font='bold 90px monospace';ctx.textAlign='center';ctx.textBaseline='middle';
    const width=Math.ceil(ctx.measureText(copy).width)+24;
    c.width=width;ctx.font='bold 90px monospace';ctx.textAlign='center';ctx.textBaseline='middle';
    ctx.fillStyle='#182022';ctx.fillRect(0,0,width,128);
    ctx.fillStyle=colour;ctx.fillText(copy,width/2,65);
    const texture=new THREE.CanvasTexture(c);texture.colorSpace=THREE.SRGBColorSpace;textures.push(texture);
    const mesh=new THREE.Mesh(new THREE.PlaneGeometry(w,h),new THREE.MeshBasicMaterial({map:texture,transparent:true,depthWrite:false,toneMapped:false}));
    assembly.add(mesh);return mesh;
  }
  const segments=[[0,2,'MAKER'],[3,7,'DESCRIPTOR'],[8,8,'CHECK'],[9,9,'YEAR'],[10,10,'PLANT'],[11,16,'SERIAL']] as const;
  function spread(i:number){return (i-8)*.44+segments.findIndex(([a,b])=>i>=a&&i<=b)*.095-.24}
  const tags=segments.map(([a,b,name])=>{
    const tag=label(name,name.length*.095,.20);
    tag.position.set((spread(a)+spread(b))/2,2.4,1);return tag;
  });
  const arithmetic=proof.cells.map(({value,weight,product},i)=>{
    const text=label(value+'×'+weight, .34,.18);
    text.position.set(spread(i),1.54,1.05);
    const term=label(String(product),.12*String(product).length,.21);
    term.position.set(spread(i),1.30,1.05);
    return [text,term];
  }).flat();
  const result=label(proof.sum+' ÷ 11 = 23  R '+proof.remainder+'   /   '+answer.status.toUpperCase(),5,.42,'#bcf5bc');
  result.position.set(0,.65,1);
  const checkLamp=new THREE.Mesh(new THREE.BoxGeometry(.39,.048,.07),new THREE.MeshBasicMaterial({color:0xb9efa6}));
  assembly.add(checkLamp);
  // Machine oil and fine scoring break up the dark bench behind the specimen.
  const benchCanvas=document.createElement('canvas');
  benchCanvas.width=1024;benchCanvas.height=768;
  const bench=benchCanvas.getContext('2d')!;
  let seed=253;
  const random=()=>{seed=(Math.imul(1664525,seed)+1013904223)>>>0;return seed/4294967296};
  const pixels=bench.createImageData(1024,768);
  for(let y=0;y<768;y++) for(let x=0;x<1024;x++){
    const index=(y*1024+x)*4;
    const grain=random()*6+2*Math.sin(y*.14)+1.5*Math.cos(.011*x+.009*y);
    pixels.data.set([36+grain,45+grain,46+grain,255],index);
  }
  bench.putImageData(pixels,0,0);
  for(let i=0;i<160;i++){
    const x=random()*1024,y=random()*768,length=6+random()*95;
    bench.strokeStyle=i%3?'rgba(0,0,0,.13)':'rgba(183,188,171,.10)';
    bench.lineWidth=.45+random()*.8;bench.beginPath();bench.moveTo(x,y);
    bench.lineTo(x+length,y+length*(random()-.5)*.48);bench.stroke();
  }
  const bedTexture=new THREE.CanvasTexture(benchCanvas);
  bedTexture.colorSpace=THREE.SRGBColorSpace;
  bedTexture.wrapS=bedTexture.wrapT=THREE.RepeatWrapping;
  bedTexture.repeat.set(8,8);textures.push(bedTexture);
  const bed=new THREE.Mesh(new THREE.PlaneGeometry(96,72),
    new THREE.MeshBasicMaterial({map:bedTexture,color:0xbec6c0}));
  bed.position.z=-2.3;scene.add(bed);
  // Soft contact shadow between the plate's backing and the work surface.
  const shadowCanvas=document.createElement('canvas');shadowCanvas.width=512;shadowCanvas.height=256;
  const shadowContext=shadowCanvas.getContext('2d')!;
  shadowContext.filter='blur(14px)';shadowContext.fillStyle='#000';
  shadowContext.fillRect(40,30,432,196);
  const shadowTexture=new THREE.CanvasTexture(shadowCanvas);textures.push(shadowTexture);
  const shadow=new THREE.Mesh(new THREE.PlaneGeometry(9.5,4.6),
    new THREE.MeshBasicMaterial({map:shadowTexture,transparent:true,opacity:.83,depthWrite:false}));
  assembly.add(shadow);shadow.position.set(.12,-.13,-.42);
  let aspect=1;
  return {
    seek(seconds:number){
      const beat=moment(seconds);
      assembly.rotation.set(.15*(1-beat.camera)-.045+.15*beat.close,
        -.23*(1-beat.camera)-.14*beat.close,-.068*(1-beat.camera)-.036*beat.close);
      const standalone=canvas.parentElement?.dataset.standalone==='true';
      const distance=Math.max(standalone?9.5:13.9,(standalone?18.6:16.6)/aspect)*(1+beat.camera*.035);
      camera.position.set(-.95*beat.close,0,distance/(1+(standalone?.17:.52)*beat.close));
      assembly.position.y=(aspect<.9 && !standalone ? .10*distance*Math.tan(16*Math.PI/180) : 0)-beat.camera*.28;
      lamp.position.set(-6+10*beat.sweep,4,1+3*beat.light);
      grazing.position.set(-4.5+9.8*beat.lampTravel,1.05,1.3);
      grazing.intensity=(18+42*Math.sin(Math.PI*beat.lampTravel))*(1-beat.camera);
      lamp.intensity=.14+2.25*beat.light;rim.intensity=.34+.88*beat.light;
      scene.environmentRotation.y=-.24+.6*beat.lampTravel;
      scene.environmentIntensity=.16+.58*beat.light;
      for(const outline of outlines){
        outline.visible=beat.boxes>.001;outline.position.z=.082+.31*beat.boxes;outline.material.opacity=beat.boxes;
      }
      glyphs.forEach((tile,i)=>{
        const {lift,groups,lock}=moment(seconds,i);
        const start=(143+i*82)/200-4;
        tile.visible=lift>.001;
        tile.position.set(THREE.MathUtils.lerp(start,spread(i),groups),
          .14+lift*(1.88+.22*Math.sin(Math.PI*lift+i*.13)),.075+lift*.91+(i===8?.27*(groups-lock):0));
        tile.rotation.x=-.42*Math.sin(Math.PI*lift);
      });
      for(const tag of tags){tag.visible=beat.groups>.02;tag.material.opacity=beat.groups}
      for(const term of arithmetic){term.visible=beat.proof>.02;term.material.opacity=beat.proof}
      result.visible=beat.lock>.94;
      checkLamp.visible=result.visible;checkLamp.position.copy(glyphs[8].position);checkLamp.position.y-=.34;
      renderer.render(scene,camera);
    },
    resize(w:number,h:number){
      aspect=w/h;camera.aspect=aspect;camera.updateProjectionMatrix();renderer.setSize(w,h,false);
    },
    setQuality({pixelRatio}:{pixelRatio:number}){renderer.setPixelRatio(pixelRatio)},
    dispose(){
      const materials=new Set<THREE.Material>();
      scene.traverse(object=>{if(object instanceof THREE.Mesh || object instanceof THREE.Line){
        object.geometry.dispose();for(const m of [object.material].flat())materials.add(m);
      }});
      for(const m of materials)m.dispose();
      for(const t of textures)t.dispose();
      reflections.dispose();renderer.dispose();renderer.forceContextLoss();
    }
  };
}
