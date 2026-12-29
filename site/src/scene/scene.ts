import * as THREE from 'three';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import plateUrl from '../data/plate.jpg?url';
import normalUrl from '../data/relief.webp?url';
import answer from '../data/answer.json';
import { moment } from './timeline';

const loader = new THREE.TextureLoader();
export async function loadData(){
  const [face, normal] = await Promise.all([plateUrl,normalUrl].map(url=>loader.loadAsync(url)));
  face.colorSpace = THREE.SRGBColorSpace;
  return {face,normal};
}
export function createScene(canvas:HTMLCanvasElement,{face,normal}:Awaited<ReturnType<typeof loadData>>) {
  const renderer = new THREE.WebGLRenderer({canvas,antialias:true});
  renderer.setClearColor(0x12191b);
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
  // The narrow aperture of the moving work light limits the light spilling
  // onto the face. Later stages open the fill to reveal the entire plate.
  const slit = {value:-.28};
  const fill = {value:0};
  surface.onBeforeCompile = shader => {
    shader.uniforms.stampSlit = slit;
    shader.uniforms.stampFill = fill;
    shader.fragmentShader = 'uniform float stampSlit;\nuniform float stampFill;\n' + shader.fragmentShader;
    shader.fragmentShader = shader.fragmentShader.replace('#include <opaque_fragment>', `
      float beamDistance = vMapUv.x + .095*(vMapUv.y-.50) - stampSlit;
      float beam = exp(-beamDistance*beamDistance/.009);
      float penumbra = exp(-beamDistance*beamDistance/.037);
      outgoingLight *= mix(.052 + 1.24*beam + .045*penumbra, 1., stampFill);
      #include <opaque_fragment>
    `);
  };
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
  const proofPanel=canvas.closest('.film-art')?.querySelector<HTMLElement>('.proof-plate');
  // The factory runs before the canvas is mounted. Resolve its sibling on first draw.
  let panel=proofPanel;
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
  const checkLamp=new THREE.Mesh(new THREE.BoxGeometry(.39,.048,.07),new THREE.MeshBasicMaterial({color:0xb9efa6}));
  assembly.add(checkLamp);
  // Soft contact shadow between the plate's backing and the work surface.
  const shadowCanvas=document.createElement('canvas');shadowCanvas.width=512;shadowCanvas.height=256;
  const shadowContext=shadowCanvas.getContext('2d')!;
  shadowContext.filter='blur(14px)';shadowContext.fillStyle='#000';
  shadowContext.fillRect(40,30,432,196);
  const shadowTexture=new THREE.CanvasTexture(shadowCanvas);textures.push(shadowTexture);
  const shadow=new THREE.Mesh(new THREE.PlaneGeometry(9.5,4.6),
    new THREE.MeshBasicMaterial({map:shadowTexture,transparent:true,opacity:.83,depthWrite:false}));
  assembly.add(shadow);shadow.position.set(.12,-.13,-.42);
  const benchLip=new THREE.Mesh(new THREE.BoxGeometry(36,.075,.36),new THREE.MeshStandardMaterial({color:0x343735,metalness:.42,roughness:.8}));
  benchLip.position.set(0,-2.08,-.68);benchLip.rotation.z=-.027;scene.add(benchLip);
  let aspect=1;
  return {
    seek(seconds:number){
      const beat=moment(seconds);
      panel??=canvas.parentElement?.querySelector<HTMLElement>('.proof-plate');
      if(panel){
        panel.hidden=beat.proof===0;
        panel.style.opacity=String(beat.proof);
        panel.toggleAttribute('data-seated',beat.lock>=.999);
      }
      assembly.rotation.set(.15*(1-beat.camera)-.045+.15*beat.close,
        -.23*(1-beat.camera)-.14*beat.close,-.068*(1-beat.camera)-.036*beat.close);
      const standalone=canvas.parentElement?.dataset.standalone==='true';
      const distance=Math.max(standalone?9.5:13.9,(standalone?18.6:16.6)/aspect)*(1+beat.camera*.035);
      camera.position.set(-.55*beat.close,0,distance/(1+(standalone?.07:.32)*beat.close));
      assembly.position.y=(aspect<.9 && !standalone ? .10*distance*Math.tan(16*Math.PI/180) : 0)-beat.camera*.40 - distance*Math.tan(16*Math.PI/180)*.24*beat.proof;
      assembly.scale.setScalar(1-.56*beat.proof);
      lamp.position.set(-6+10*beat.sweep,4,1+3*beat.light);
      slit.value=-.29+1.67*beat.lampTravel;
      fill.value=beat.fill;
      alloy.color.setScalar(.18+.61*Math.max(beat.fill,.38*Math.sin(Math.PI*beat.lampTravel)));
      grazing.position.set(-6.25+13.36*beat.lampTravel,1.05,1.3);
      grazing.intensity=(18+42*Math.sin(Math.PI*beat.lampTravel))*(1-beat.camera);
      lamp.intensity=.14+2.25*beat.light;rim.intensity=.34+.88*beat.light;
      scene.environmentRotation.y=-.24+.6*beat.lampTravel;
      scene.environmentIntensity=.19+.52*beat.light;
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
      
      checkLamp.visible=beat.proof>.95 && beat.lock>.99;checkLamp.position.copy(glyphs[8].position);checkLamp.position.y-=.34;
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
