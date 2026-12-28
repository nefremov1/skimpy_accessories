"""Synthetic fixtures; do not redistribute game or accessory meshes."""
import struct
import unittest
from unittest.mock import patch
from pathlib import Path
import tempfile
try:
    import numpy as np
    import create_compatible_files as morph
    morph.load_morph_dependencies()
except (ImportError, ValueError):
    morph = None

def field(name, values):
    return b"!" + bytes([len(name)]) + name.encode() + b"f" + struct.pack("<I", len(values)) + struct.pack("<" + "f" * len(values), *values)

@unittest.skipIf(morph is None, "Morph tests require NumPy/SciPy")
class MorphTests(unittest.TestCase):
    def test_repeated_material_groups(self):
        data = b"@@b@[object\0[[shape\0[[[mesh\0" + field("p", [1,2,3]) + b"[[[mesh\0" + field("p", [4,5,6])
        parts = list(morph.groups(data).values())
        self.assertEqual(len(parts), 2)
        np.testing.assert_array_equal(morph.read(data, parts[1][("p",)]), [4,5,6])

    def test_surface_barycentric_weights(self):
        p = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        tri = np.array([[0,1,2]])
        idx, weights = morph.surface(np.array([[.2,.3,.4],[2.,0.,0.]]), p, tri)
        np.testing.assert_allclose(weights.sum(axis=1), [1,1])
        np.testing.assert_allclose(np.sum(p[idx]*weights[...,None],axis=1), [[.2,.3,0],[1,0,0]])
        self.assertTrue((weights >= 0).all())

    def test_validated_profiles_are_unchanged(self):
        self.assertEqual(set(morph.PROFILES["vanilla"]), {"lida_l_harness_1"})
        self.assertEqual(set(morph.PROFILES["cbo"]), {"lida_l_harness_1","lida_skimpy_plate"})
        self.assertEqual(len(morph.COMMON),5)
        self.assertEqual(len(morph.CBO),12)

    def test_discovered_profiles_cover_every_remaining_outfit(self):
        self.assertEqual({(gender, basename or folder) for gender, folder, basename, _ in morph.DISCOVERED_CBO}, {
            ("female", "lida_dress_harness"), ("female", "lida_asymmetric_dress"),
            ("female", "lida_plunge_dress"), ("female", "lida_skimpy_plate_legs"),
            ("male", "lida_l_harness_1")})

    def test_male_body_discovery_uses_real_binding_and_checks_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body = root / morph.PORTRAITS / "male_body"
            (body / "blendshapes").mkdir(parents=True)
            (body / "blendshapes" / "actual_morph.mesh").write_bytes(b"fixture")
            (body / "male_body.asset").write_text(
                'blend_shape = { id = "actual" type = "blendshapes/actual_morph.mesh" }\n'
                'blend_shape = { id = "missing" type = "blendshapes/missing.mesh" }\n'
                'attribute = { name = "bs_body_shoulders_max" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_shoulders_min" blend_shape = "missing" }\n'
                'attribute = { name = "bs_body_unrelated" blend_shape = "actual" }\n')
            self.assertEqual(morph.discover_body_targets([root], "male", "harness"),
                             {"shoulders_max": Path("blendshapes/actual_morph.mesh")})

    def test_adaptive_discovery_uses_body_bindings_and_excludes_non_clothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            body = root / morph.PORTRAITS / "female_body"
            (body / "blendshapes").mkdir(parents=True)
            (body / "blendshapes" / "actual.mesh").write_bytes(b"fixture")
            (body / "female_body.asset").write_text(
                'blend_shape = { id = "actual" type = "blendshapes/actual.mesh" }\n'
                'blend_shape = { id = "missing" type = "blendshapes/missing.mesh" }\n'
                'attribute = { name = "bs_body_shoulders_max" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_shoulders_min" blend_shape = "missing" }\n'
                'attribute = { name = "bs_body_muscular_type_2" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_slim_1" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_abs" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_thighs_min" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_shrink_arms" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_clothed" blend_shape = "actual" }\n'
                'attribute = { name = "bs_body_unrelated" blend_shape = "actual" }\n')
            self.assertEqual(morph.discover_body_targets([root], "female", "clothing"),
                             {attr: Path("blendshapes/actual.mesh") for attr in
                              ("shoulders_max", "muscular_type_2", "slim_1", "abs", "thighs_min")})

    def test_unified_clothing_profiles_cover_all_seven_models_in_both_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            for profile in ("vanilla", "cbo"):
                output = Path(tmp) / profile
                candidates = {"shoulders_max": Path("shoulders.mesh"),
                              "breast_shape_1": Path("other.mesh")}
                def discover(layers, gender, kind):
                    self.assertEqual(kind, "clothing")
                    return candidates
                with patch.object(morph, "discover_body_targets", side_effect=discover), \
                     patch.object(morph, "transfer_accessory", return_value=0) as transfer:
                    morph.generate_morph_profile(Path(tmp), output, [], profile)
                    self.assertEqual(transfer.call_count, 7)
                    calls = transfer.call_args_list
                    self.assertEqual({(c.args[5], c.args[6] or c.args[3]) for c in calls},
                                     {(gender, basename or folder) for gender, folder, basename in morph.CLOTHING_MODELS})
                    for c in calls:
                        expected = (morph.PROFILES[profile].get(c.args[3], {})
                                    if c.args[5] == "female" and c.args[6] is None else {})
                        self.assertEqual(c.args[4], {k: candidates.get(k, v) for k, v in expected.items()})
                        self.assertEqual(c.kwargs["optional_targets"],
                                         {k: v for k, v in candidates.items() if k not in expected})

    def test_discover_future_garment_but_not_collar_or_missing_mesh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("lida_new_dress", "lida_new_collar", "lida_missing_dress"):
                rel = morph.accessory_relative("female", name)
                asset = root / rel
                asset.parent.mkdir(parents=True)
                asset.write_text("fixture")
                if name != "lida_missing_dress":
                    asset.with_suffix(".mesh").write_bytes(b"fixture")
            models = morph.discover_clothing_models(root)
            self.assertEqual(len(models), 8)
            self.assertIn(("female", "lida_new_dress", None), models)
            self.assertNotIn(("female", "lida_new_collar", None), models)

    def test_incompatible_optional_garment_does_not_block_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "output"
            def generate(source, destination, layers, folder, fixed, gender, basename, **kwargs):
                if folder == "lida_dress_harness":
                    (destination / "partial.txt").write_text("partial")
                    raise ValueError("incompatible template")
                (destination / ((basename or folder) + gender + ".txt")).write_text("valid")
                return 1
            with patch.object(morph, "discover_body_targets", return_value={"abs": Path("actual.mesh")}), \
                 patch.object(morph, "transfer_accessory", side_effect=generate):
                count = morph.generate_morph_profile(Path(tmp), output, [], "cbo")
            self.assertEqual(count, 6)
            self.assertEqual(len(list(output.glob("*.txt"))), 6)
            self.assertFalse((output / "partial.txt").exists())

    def test_cbo_does_not_inherit_unadapted_vanilla_asset(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, base, output = (Path(tmp) / x for x in ("source", "base", "cbo"))
            rel = morph.accessory_relative("female", "lida_dress_harness")
            for directory, content in ((source, "original"), (base, "vanilla morphs")):
                (directory / rel).parent.mkdir(parents=True)
                (directory / rel).write_text(content)
            morph.restore_original_unadapted_assets(source, base, output)
            self.assertEqual((output / rel).read_text(), "original")
            (output / rel).write_text("valid CBO morphs")
            morph.restore_original_unadapted_assets(source, base, output)
            self.assertEqual((output / rel).read_text(), "valid CBO morphs")

    def test_transfer_adaptive_morphs_preserves_existing_and_skips_zero_invalid(self):
        # Actual synthetic PDX mesh serialization, no assets from the game.
        def mesh(points):
            f = lambda n, v: field(n, np.asarray(v).ravel())
            tri = b"!\x03tri" + b"i" + struct.pack("<I3i", 3, 0, 1, 2)
            return (b"@@b@[object\0[[shape\0[[[mesh\0"
                    + f("p", points) + f("n", [[0,0,1]]*3)
                    + f("ta", [[1,0,0,1]]*3) + f("u0", [[0,0],[1,0],[0,1]])
                    + tri + f("boundingsphere", [0,0,0,1])
                    + b"[[[[aabb\0" + f("min", [0,0,0]) + f("max", [1,1,1]))
        positions = np.array([[0.,0.,0.],[1.,0.,0.],[0.,1.,0.]])
        with tempfile.TemporaryDirectory() as tmp:
            source, output = Path(tmp) / "source", Path(tmp) / "output"
            rel = morph.accessory_relative("female", "lida_l_harness_1")
            asset = source / rel
            asset.parent.mkdir(parents=True)
            prefix = asset.stem
            template = prefix + "_bs_fat"
            author = ('pdxmesh = {\n'
                      f'\tblend_shape = {{ id = "{template}" type = "{template}.mesh" }}\n'
                      '\tmeshsettings = {}\n}\nentity = {\n'
                      f'\tattribute = {{ name = "bs_body_fat_1" blend_shape = "{template}" }}\n'
                      '}\n')
            asset.write_text(author)
            base_mesh = mesh(positions + [0,0,.05])
            asset.with_suffix(".mesh").write_bytes(base_mesh)
            (asset.parent / (template + ".mesh")).write_bytes(base_mesh)
            # Existing unbound filename is also protected from overwrite.
            collision = asset.parent / (prefix + "_bs_shoulders_max.mesh")
            collision.write_bytes(b"author mesh")
            body = morph.one_mesh(mesh(positions))
            changed = morph.one_mesh(mesh(positions + [.1,0,0]))
            def body_morph(layers, name, gender):
                if name == "invalid":
                    raise ValueError("incompatible")
                return Path("body"), body, body if name == "zero" else changed
            with patch.object(morph, "effective_body", return_value=body), \
                 patch.object(morph, "body_morph", side_effect=body_morph) as read_body:
                count = morph.transfer_accessory(source, output, [], "lida_l_harness_1",
                                                 {"breast_shape_1": "fixed"},
                                                 optional_targets={"fat_1": "already_bound", "shoulders_max": "good",
                                                                   "waist_min": "zero", "abs": "invalid",
                                                                   "slim_1": "good"})
            self.assertEqual(count, 3)
            result = (output / rel).read_text()
            self.assertIn('name = "bs_body_fat_1"', result)
            self.assertNotIn('name = "bs_body_waist_min"', result)
            self.assertNotIn('name = "bs_body_abs"', result)
            self.assertIn('name = "bs_body_slim_1"', result)
            self.assertIn(prefix + "_bs_shoulders_max_adaptive_1", result)
            self.assertEqual(collision.read_bytes(), b"author mesh")
            self.assertEqual(asset.read_text(), author)
            self.assertEqual(asset.with_suffix(".mesh").read_bytes(), base_mesh)
            self.assertEqual(len(list((output / rel).parent.glob("*.mesh"))), 3)
            generated = morph.one_mesh((output / rel).parent.joinpath(prefix + "_bs_shoulders_max_adaptive_1.mesh").read_bytes())
            np.testing.assert_allclose(generated[("p",)].reshape(-1,3),
                                       positions + [.1,0,.05], atol=1e-6)
            self.assertNotIn("already_bound", [c.args[1] for c in read_body.call_args_list])

    def test_invalid_binary_rejected(self):
        with self.assertRaises(ValueError):
            morph.parse(b"not a mesh")

