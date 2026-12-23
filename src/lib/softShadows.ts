import * as THREE from "three";

/**
 * Shadows of a wide lamp: crisp where the surfaces touch (the fold under the breast), soft where the shadow falls from
 * afar (the arm on the abdomen). The mean distance of what covers a point gives the width of the edge. Replaces the
 * shadow test of three.js for every material; importing this module is enough.
 *
 * `light.shadow.radius` carries the size of the lamp in units of the shadow map: see `lampRadius`.
 *
 * The point tested is moved a little off the surface, along the smooth normal of the side that is seen: three.js moves
 * it along the normal of the mesh, and a mesh turned inwards (the skin patches of the operations, some muscles and
 * fasciae of Z-Anatomy) fell behind itself, into its own shadow.
 *
 * Where the light grazes a surface and just past there, a round body does not shade itself: the skin goes on being lit a
 * little past that line (skinShader.ts), and the map, made of flat triangles, cut that soft edge into teeth. What covers
 * the point has to be farther than the body itself would be (`own`); the arm on the abdomen or the breast on the ribs is.
 * Nothing in the test may jump on that line: all of it is a smooth function of the angle to the lamp.
 */
const LAMP = 0.13; // tangent of the angle under which a point of the skin sees half the lamp
const COVER_SAMPLES = 12;
const EDGE_SAMPLES = 24;

/** near and far planes of the camera of the shadows (world units) */
export const SHADOW_LENS = { near: 1, far: 18 };
const DEPTH = SHADOW_LENS.far - SHADOW_LENS.near;
/** world units: how far through itself a body is still "itself" where the light has gone past it by the most the skin is lit */
const BODY = 0.85;
/** world units: how far off the surface the point is tested */
const OFF = 0.01;

/** `shadow.radius` for a shadow camera of the given half width. */
export const lampRadius = (half: number) => (LAMP * DEPTH) / (2 * half);

const SHADOW = /* glsl */ `
	// the surface (without its relief) as the lamp sees it: x and y across the map, z towards the lamp. Set before each test
	vec3 shadowFacing = vec3( 0.0, 0.0, 1.0 );
	vec3 facingLamp( const in vec3 normal, const in vec3 towards ) {
		vec3 z = inverseTransformDirection( towards, viewMatrix ), n = inverseTransformDirection( normal, viewMatrix );
		vec3 x = normalize( cross( vec3( 0.0, 1.0, 0.0 ), z ) );
		return vec3( dot( n, x ), dot( n, cross( z, x ) ), dot( n, z ) );
	}
	vec2 lampSample( const in int i, const in int n, const in float turn ) {
		float angle = float( i ) * 2.39996323 + turn;
		return sqrt( ( float( i ) + 0.5 ) / float( n ) ) * vec2( cos( angle ), sin( angle ) );
	}

	float getShadow( sampler2D shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
		vec3 at = shadowCoord.xyz / shadowCoord.w;
		float perUnit = shadowRadius / ${(LAMP * DEPTH).toFixed(3)}; // of the map, across; 1 / DEPTH in depth
		at += ${OFF} * shadowFacing * vec3( perUnit, perUnit, ${(-1 / DEPTH).toFixed(5)} );
		// each sample is compared with the plane of the surface, not with its centre: no stripes on what the light grazes.
		// The plane comes from the smooth normal: with that of each triangle the edge of the shadow took their shape
		vec2 slope = shadowFacing.xy * shadowFacing.z / ( shadowFacing.z * shadowFacing.z + 0.01 ) * ${(1 / DEPTH).toFixed(5)} / max( perUnit, 1e-4 );
		float past = clamp( ( 0.3 - shadowFacing.z ) / 0.6, 0.0, 1.0 );
		float own = ${(BODY / DEPTH).toFixed(5)} * past * past;
		at.z += shadowBias - own;
		if ( at.x < 0.0 || at.x > 1.0 || at.y < 0.0 || at.y > 1.0 || at.z > 1.0 ) return 1.0;
		float turn = 6.2831853 * fract( 52.9829189 * fract( dot( gl_FragCoord.xy, vec2( 0.06711056, 0.00583715 ) ) ) );
		float reach = 0.07 * shadowRadius;
		float distance = 0.0, covers = 0.0;
		for ( int i = 0; i < ${COVER_SAMPLES}; i ++ ) {
			vec2 to = lampSample( i, ${COVER_SAMPLES}, turn ) * reach;
			float gap = at.z + dot( slope, to ) - unpackRGBAToDepth( texture2D( shadowMap, at.xy + to ) );
			if ( gap > 0.0 ) { distance += gap; covers += 1.0; }
		}
		if ( covers < 0.5 ) return 1.0;
		float width = clamp( distance / covers * shadowRadius, 1.5 / shadowMapSize.x, reach );
		float lit = 0.0;
		for ( int i = 0; i < ${EDGE_SAMPLES}; i ++ ) {
			vec2 to = lampSample( i, ${EDGE_SAMPLES}, turn ) * width;
			lit += step( at.z + dot( slope, to ), unpackRGBAToDepth( texture2D( shadowMap, at.xy + to ) ) );
		}
		return mix( 1.0, lit / ${EDGE_SAMPLES.toFixed(1)}, shadowIntensity );
	}
`;

const chunk = THREE.ShaderChunk.shadowmap_pars_fragment;
const END = "return mix( 1.0, shadow, shadowIntensity );";
const from = chunk.indexOf("float getShadow(");
const to = chunk.indexOf("}", chunk.indexOf(END)) + 1;
if (from > 0 && chunk.includes(END)) THREE.ShaderChunk.shadowmap_pars_fragment = chunk.slice(0, from) + SHADOW + chunk.slice(to);

const TEST = "directLight.color *= ( directLight.visible && receiveShadow ) ? getShadow( directionalShadowMap[ i ]";
THREE.ShaderChunk.lights_fragment_begin = THREE.ShaderChunk.lights_fragment_begin.replace(TEST, `shadowFacing = facingLamp( nonPerturbedNormal, directLight.direction );\n\t\t${TEST}`);
