import * as THREE from "three";

/**
 * Shadows of a wide lamp: crisp where the surfaces touch (the fold under the breast), soft where the shadow falls from
 * afar (the arm on the abdomen). The mean distance of what covers a point gives the width of the edge. Replaces the
 * shadow test of three.js for every material; importing this module is enough.
 *
 * `light.shadow.radius` carries the size of the lamp in units of the shadow map: see `lampRadius`.
 *
 * The point tested is moved a little off the surface, towards the lamp, whichever way the triangles face: three.js moves
 * it along the normal, and a mesh turned inwards (the skin patches of the operations, some muscles and fasciae of
 * Z-Anatomy) fell behind itself, into its own shadow.
 */
const LAMP = 0.13; // tangent of the angle under which a point of the skin sees half the lamp
const COVER_SAMPLES = 12;
const EDGE_SAMPLES = 24;

/** `shadow.radius` for a shadow camera of the given half width and depth. */
export const lampRadius = (half: number, depth: number) => (LAMP * depth) / (2 * half);

const SHADOW = /* glsl */ `
	vec2 lampSample( const in int i, const in int n, const in float turn ) {
		float angle = float( i ) * 2.39996323 + turn;
		return sqrt( ( float( i ) + 0.5 ) / float( n ) ) * vec2( cos( angle ), sin( angle ) );
	}

	float getShadow( sampler2D shadowMap, vec2 shadowMapSize, float shadowIntensity, float shadowBias, float shadowRadius, vec4 shadowCoord ) {
		vec3 at = shadowCoord.xyz / shadowCoord.w;
		// each sample is compared with the plane of the surface, not with its centre: no stripes on what the light grazes
		vec3 along = dFdx( at ), across = dFdy( at );
		float area = along.x * across.y - along.y * across.x;
		vec2 slope = abs( area ) > 1e-14 ? vec2( across.y * along.z - along.y * across.z, along.x * across.z - across.x * along.z ) / area : vec2( 0.0 );
		float steepest = 5.0 * ${LAMP.toFixed(3)} / max( shadowRadius, 1e-4 );
		slope = clamp( slope, - steepest, steepest );
		at.z += shadowBias;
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

const OFFSET = "shadowWorldNormal * directionalLightShadows[ i ].shadowNormalBias";
const AWAY = "dot( vec3( directionalShadowMatrix[ i ][ 0 ].z, directionalShadowMatrix[ i ][ 1 ].z, directionalShadowMatrix[ i ][ 2 ].z ), shadowWorldNormal )";
THREE.ShaderChunk.shadowmap_vertex = THREE.ShaderChunk.shadowmap_vertex.replace(OFFSET, `( ${AWAY} > 0.0 ? - 1.0 : 1.0 ) * ${OFFSET}`);
