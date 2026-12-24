// Original highland material sheet and oak leaf cutout. esbuild turns the
// files into inline data URLs. The images are decoded exactly once, then
// shared between course changes and both camera passes.
import * as T from 'three';
import groundSheet from './highlands.png';
import oakSheet from './oak.png';

let surfaces, leaves;

async function load(url) {
  const img=new Image();
  img.src=url;
  await img.decode();
  const texture=new T.Texture(img);
  texture.colorSpace=T.SRGBColorSpace;
  texture.anisotropy=4;
  texture.needsUpdate=true;
  return texture;
}

export async function prepareSurfaces() {
  [surfaces,leaves]=await Promise.all([load(groundSheet),load(oakSheet)]);
}

export function foliage() {
  // Real branch meshes locate the clusters. Alpha-test eliminates ordering
  // artefacts when viewing either side of their interlocking leaf sprays.
  const mat=new T.MeshLambertMaterial({
    map:leaves,alphaTest:.48,side:T.DoubleSide,color:0xc8dbb3,
    emissiveMap:leaves,emissive:0x48523c,
  });
  mat.alphaToCoverage=true;
  return mat;
}

// World-space mapping preserves the apparent size of gravel, cliff bands
// and bark across differently scaled meshes. Mirror inside each quadrant.
// Explicit gradients keep minified samples out of neighbouring materials.
const surfaceCommon = `
  uniform sampler2D surfaceMap;
  varying vec3 atlasPoint;
  varying vec2 atlasData;
  vec3 tile(vec2 uv,vec2 corner) {
    vec2 m=1.-abs(2.*fract(uv*.5)-1.);
    return textureGrad(surfaceMap,corner+.012+m*.476,dFdx(uv)*.476,dFdy(uv)*.476).rgb;
  }
  float hashLand(vec2 p) {
    vec3 p3=fract(vec3(p.xyx)*.1031);
    p3+=dot(p3,p3.yzx+33.33);
    return fract((p3.x+p3.y)*p3.z);
  }
  float clouds(vec2 p) {
    vec2 u=floor(p),f=fract(p);
    f=f*f*(3.-2.*f);
    return mix(mix(hashLand(u),hashLand(u+vec2(1.,0.)),f.x),
      mix(hashLand(u+vec2(0.,1.)),hashLand(u+vec2(1.,1.)),f.x),f.y);
  }
  const mat2 twist=mat2(.817,.576,-.576,.817);
  const vec2 turf=vec2(.0,.5), gravel=vec2(.5,.5);
  const vec2 crag=vec2(.0,.0), timber=vec2(.5,.0);
  // Height variation and steep slopes decide how much weathered stone is
  // exposed below the grass. Project faces from all three directions.
  vec3 stone(vec3 p, vec3 n) {
    vec3 w=pow(abs(n),vec3(4.));
    w/=max(.0001,w.x+w.y+w.z);
    vec2 a=p.zy*.125, b=p.xz*.133, c=p.xy*.125;
    vec3 broad=tile(a,crag)*w.x+tile(b,crag)*w.y+tile(c,crag)*w.z;
    vec3 grit=tile(twist*vec2(p.x+p.z*.68,p.y-p.z*.33)*.426,crag);
    vec3 tone=mix(vec3(.76,.81,.92),vec3(1.12,1.1,1.06),clouds(p.xz*.095+p.y*.04));
    return broad*mix(vec3(.74),grit*3.5,.27)*tone;
  }
`;

const landscape = `
  vec3 p=atlasPoint;
  vec3 n=normalize(cross(dFdx(p),dFdy(p)));
  vec2 ground=p.xz;
  float patchy=clouds(ground*.43)*.6+clouds(ground*1.65)*.4;
  float broad=clouds(ground*.15);
  float path=1.-smoothstep(-.72,.77,atlasData.x+(patchy-.5)*1.25);
  vec3 straw=tile(ground*.203,turf);
  vec3 under=tile(twist*ground*.49,turf);
  vec3 grass=mix(straw,under,.32)*mix(vec3(.59,.83,.54),vec3(1.03,1.32,1.11),broad);
  vec3 paving=tile(ground*.304+vec2(.034*clouds(ground*.67)),gravel);
  vec3 dust=tile(twist*ground*.87,gravel);
  vec3 earth=mix(paving,dust,.31)*vec3(.8,.91,1.04);
  float weather=smoothstep(.04,.95,patchy);
  vec3 road=mix(earth,grass,.11+.27*weather);
  vec3 soil=mix(grass,road,path);
  float exposed=1.-smoothstep(.50,.87,abs(n.y)+(broad-.5)*.12);
  vec3 cliffs=stone(p,n);
  // Subtle two-track wear, occasional green growth in the stony path.
  float worn=1.-smoothstep(.02,.4,abs(abs(atlasData.y)-.68));
  soil=mix(soil,earth,worn*path*.34);
  diffuseColor.rgb*=mix(soil,cliffs,exposed)*(.83+.33*patchy);
`;

const rock = `
  vec3 p=atlasPoint;
  vec3 n=normalize(cross(dFdx(p),dFdy(p)));
  vec3 cliff=stone(p,n);
  float moss=smoothstep(.64,.93,n.y+clouds(p.xz*.65)*.18);
  vec3 lichen=tile(p.xz*.13,turf)*vec3(.76,.92,.69);
  diffuseColor.rgb*=mix(cliff,lichen,moss*.74);
`;

// Dressed slate uses finer, cool stone grain on every face. Moss is
// reserved for weathered boulders on the hillside.
const masonry = `
  vec3 p=atlasPoint;
  vec3 n=normalize(cross(dFdx(p),dFdy(p)));
  vec3 fleck=stone(p*3.21,n);
  float grey=dot(fleck,vec3(.34,.5,.16));
  diffuseColor.rgb*=mix(vec3(grey),fleck,.27)*vec3(1.01,1.21,1.63)+vec3(.031,.04,.051);
`;

const wood = `
  vec3 trunk=tile(atlasData,timber);
  diffuseColor.rgb*=trunk*vec3(.79,.72,.66);
`;

export function material(kind) {
  const formula={slope:landscape,stone:rock,oak:wood,masonry}[kind];
  if(!formula || !surfaces) throw new Error('Texture unavailable');
  const mat=new T.MeshLambertMaterial({vertexColors:kind==='slope'});
  mat.customProgramCacheKey=()=>kind;
  mat.onBeforeCompile=shader=>{
    shader.uniforms.surfaceMap={value:surfaces};
    shader.vertexShader='varying vec3 atlasPoint; varying vec2 atlasData;\n'+shader.vertexShader.replace(
      '#include <project_vertex>', `
        #include <project_vertex>
        vec4 local=vec4(transformed,1.);
        #ifdef USE_INSTANCING
          local=instanceMatrix*local;
        #endif
        atlasPoint=(modelMatrix*local).xyz;
        atlasData=uv;`);
    shader.fragmentShader=surfaceCommon+shader.fragmentShader.replace('#include <map_fragment>',formula);
  };
  return mat;
}
