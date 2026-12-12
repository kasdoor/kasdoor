from PIL import Image

img = Image.open("web/public/brand/logo.png")
img = img.resize((1185, 256), Image.Resampling.LANCZOS)
img.save("web/public/brand/logo_1185x256.png")