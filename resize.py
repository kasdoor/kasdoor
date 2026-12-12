from PIL import Image

img = Image.open("web/public/brand/logo.png")
img = img.resize((512, 512), Image.Resampling.LANCZOS)
img.save("web/public/brand/logo512.png")