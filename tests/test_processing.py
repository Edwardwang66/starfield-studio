import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import cv2
import tifffile
from PIL import Image

from starfield.processing import LiveStack, find_stars, remove_background


def star_image(seed=3, shift=(0, 0), noise=0.004):
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[:256, :256]
    image = 0.08 + xx * 0.0002 + yy * 0.0001
    for x, y, flux in [(38,42,.7),(85,58,.5),(160,42,.9),(205,92,.8),
                        (64,136,.6),(138,123,.9),(180,177,.7),(104,210,.8)]:
        image += flux * np.exp(-((xx-x-shift[0])**2+(yy-y-shift[1])**2)/4.5)
    return np.clip(image+rng.normal(0,noise,image.shape), 0, 1)


class ProcessingTests(unittest.TestCase):
    def test_shifted_stars_align_and_noise_decreases(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); stack=LiveStack(root/'out',max_side=256,backend='cpu')
            for i in range(8):
                # .npy is intentionally not supported: use a standard TIFF input.
                path=root/f'{i}.tif'
                Image.fromarray(star_image(i, (i%3*2, i%2*3)).astype('float32')).save(path)
                result=stack.add_frame(path)
                self.assertTrue(result['accepted'], result)
            self.assertEqual(result['count'],8)
            self.assertTrue(Path(result['preview']).exists())
            from tifffile import imread
            final=imread(result['linear'])
            self.assertLess(float(np.std(final[80:110,20:45])),0.003)
            self.assertGreater(float(final[42,38,0]),0.5)

    def test_corrupt_input_leaves_valid_stack_intact(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); stack=LiveStack(root/'out',backend='cpu')
            path=root/'ok.tif';Image.fromarray(star_image().astype('float32')).save(path)
            self.assertTrue(stack.add_frame(path)['accepted'])
            bad=root/'bad.dng';bad.write_bytes(b'broken')
            result=stack.add_frame(bad)
            self.assertFalse(result['accepted']);self.assertEqual(result['count'],1)

    def test_blank_frame_rejected_and_devices_stay_separate(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); first=LiveStack(root/'a');second=LiveStack(root/'b')
            good=root/'good.tif';Image.fromarray(star_image().astype('float32')).save(good)
            self.assertTrue(first.add_frame(good)['accepted'])
            blank=root/'blank.tif';Image.fromarray(np.zeros((256,256),dtype='float32')).save(blank)
            self.assertFalse(first.add_frame(blank)['accepted'])
            self.assertEqual(second.count,0)

    def test_validity_mask_does_not_darken_edges(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);stack=LiveStack(root/'out',max_side=256,backend='cpu')
            original_weight = None
            first_linear = None
            for i,shift in enumerate([(0,0),(12,9)]):
                path=root/f'{i}.tif';Image.fromarray(star_image(i,shift).astype('float32')).save(path)
                result=stack.add_frame(path)
                self.assertTrue(result['accepted'])
                if i == 0:
                    original_weight = stack.weights.copy()
                    first_linear = tifffile.imread(result['linear'])
            # New frame shifts left/up into the reference; bottom/right pixels
            # are uncovered and must retain the first frame's weight and flux.
            self.assertEqual(float(stack.weights[-1,-1]),float(original_weight[-1,-1]))
            final = tifffile.imread(result['linear'])
            np.testing.assert_allclose(final[-1,-1], first_linear[-1,-1], atol=1e-7)
            self.assertGreater(stack.weights[100,100], original_weight[100,100])

    def test_small_field_rotation_is_estimated_from_stars(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); stack = LiveStack(root/'out', max_side=256, backend='cpu')
            original = star_image(noise=.001).astype(np.float32)
            first = root/'first.tiff'; tifffile.imwrite(first, original)
            self.assertTrue(stack.add_frame(first)['accepted'])
            matrix = cv2.getRotationMatrix2D((128,128), 3., 1.)
            second = root/'second.tiff'
            tifffile.imwrite(second, cv2.warpAffine(original, matrix, (256,256)))
            result = stack.add_frame(second)
            self.assertTrue(result['accepted'], result)
            self.assertAlmostEqual(abs(result['metrics']['rotation_deg']), 3., delta=.2)
            self.assertLess(result['metrics']['registration_rms_px'], .4)

    def test_nonfinite_input_does_not_start_a_stack(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); stack=LiveStack(root/'out',backend='cpu')
            invalid = star_image().astype(np.float32); invalid[10,10] = np.nan
            path=root/'invalid.tiff';tifffile.imwrite(path, invalid)
            result=stack.add_frame(path)
            self.assertFalse(result['accepted']);self.assertEqual(stack.count,0)

    def test_unsupported_dng_does_not_use_embedded_rgb_as_sensor_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);stack=LiveStack(root/'out',backend='cpu')
            path=root/'preview-only.dng'
            data=np.repeat(star_image().astype(np.float32)[...,None],3,axis=2)
            tifffile.imwrite(path,data,photometric='rgb')
            with patch('rawpy.imread', side_effect=ValueError('Unsupported sensor format')):
                result=stack.add_frame(path)
            self.assertFalse(result['accepted']);self.assertEqual(stack.count,0)
            self.assertIn('No embedded-preview fallback',result['reason'])

    def test_faint_star_not_detected_per_frame_survives_bright_star_alignment(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); stack=LiveStack(root/'out',max_side=256,backend='cpu')
            yy,xx=np.mgrid[:256,:256]
            for i in range(24):
                dx,dy=i%3,i%2
                data=star_image(i,(dx,dy)).astype(np.float32)
                data+=.003*np.exp(-((xx-225-dx)**2+(yy-220-dy)**2)/4.5)
                if i == 0:
                    corrected,_=remove_background(np.repeat(data[...,None],3,axis=2))
                    points=find_stars(corrected.mean(axis=2))
                    self.assertGreater(np.linalg.norm(points-[225,220],axis=1).min(),5)
                path=root/f'{i}.tiff';tifffile.imwrite(path,data)
                result=stack.add_frame(path)
                self.assertTrue(result['accepted'],result)
            final=tifffile.imread(result['linear'])[...,0]
            background=final[190:210,210:240]
            flux=float((final[218:223,223:228]-np.median(background)).sum())
            snr=flux/(float(background.std())*5)
            self.assertGreater(snr,5.,'The undetected faint star should emerge in the stack')


if __name__=='__main__':unittest.main()
