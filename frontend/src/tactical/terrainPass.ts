import * as THREE from "three";

// The cutaway is static between camera changes. Preserve its depth when
// compositing so a player on a lower level still passes behind real cover.
export class TerrainPass {
  private target = new THREE.WebGLRenderTarget(1, 1, {
    depthTexture: new THREE.DepthTexture(1, 1, THREE.UnsignedIntType),
  });
  private surface = new THREE.PlaneGeometry(2, 2);
  private material = new THREE.ShaderMaterial({
    uniforms: {
      colorMap: { value: this.target.texture },
      depthMap: { value: this.target.depthTexture },
    },
    vertexShader:
      "varying vec2 coord; void main(){coord=uv; gl_Position=vec4(position.xy,0.0,1.0);}",
    fragmentShader: `uniform sampler2D colorMap,depthMap; varying vec2 coord;
      void main(){gl_FragColor=texture2D(colorMap,coord);gl_FragDepth=texture2D(depthMap,coord).x;
      #include <colorspace_fragment>
      }`,
    depthFunc: THREE.AlwaysDepth,
    depthWrite: true,
  });
  private background = new THREE.Scene();
  private screenCamera = new THREE.Camera();
  private projection = new THREE.Matrix4();
  private view = new THREE.Matrix4();
  private style = "";
  private dirty = true;
  constructor() {
    const quad = new THREE.Mesh(this.surface, this.material);
    quad.frustumCulled = false;
    this.background.add(quad);
  }
  resize(w: number, h: number) {
    this.target.setSize(w, h);
    this.dirty = true;
  }
  render(
    renderer: THREE.WebGLRenderer,
    scene: THREE.Scene,
    camera: THREE.Camera,
    terrain: THREE.Group,
    actors: THREE.Group,
    style: string,
  ) {
    renderer.autoClear = false;
    if (
      this.dirty ||
      style !== this.style ||
      !this.projection.equals(camera.projectionMatrix) ||
      !this.view.equals(camera.matrixWorld)
    ) {
      this.style = style;
      this.projection.copy(camera.projectionMatrix);
      this.view.copy(camera.matrixWorld);
      this.dirty = false;
      actors.visible = false;
      terrain.visible = true;
      renderer.setRenderTarget(this.target);
      renderer.clear();
      renderer.render(scene, camera);
      renderer.setRenderTarget(null);
    }
    terrain.visible = false;
    actors.visible = true;
    renderer.render(this.background, this.screenCamera);
    renderer.render(scene, camera);
  }
  dispose() {
    this.target.depthTexture?.dispose();
    this.target.dispose();
    this.surface.dispose();
    this.material.dispose();
  }
}
