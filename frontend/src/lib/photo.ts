/** Shrinks a camera photo so that it can go over a poor connection. */
export const MAX_PHOTO_BYTES = 300_000

const SIZES = [1600, 1280, 1024, 800, 640]
const QUALITIES = [0.8, 0.65, 0.5]

export type Encode = (longestSide: number, quality: number) => Promise<Blob>

/** The best-looking version that fits, or the smallest one tried. */
export async function withinLimit(encode: Encode, limit = MAX_PHOTO_BYTES): Promise<Blob> {
  let smallest: Blob | null = null
  for (const side of SIZES) {
    for (const quality of QUALITIES) {
      const blob = await encode(side, quality)
      if (blob.size <= limit) return blob
      if (!smallest || blob.size < smallest.size) smallest = blob
    }
  }
  if (!smallest) throw new Error('This photo could not be read.')
  return smallest
}

export async function compressPhoto(file: Blob): Promise<Blob> {
  const image = await createImageBitmap(file)
  const canvas = document.createElement('canvas')
  try {
    return await withinLimit((longestSide, quality) => {
      const scale = Math.min(1, longestSide / Math.max(image.width, image.height))
      canvas.width = Math.max(1, Math.round(image.width * scale))
      canvas.height = Math.max(1, Math.round(image.height * scale))
      const context = canvas.getContext('2d')
      if (!context) return Promise.reject(new Error('This photo could not be read.'))
      context.drawImage(image, 0, 0, canvas.width, canvas.height)
      return new Promise((resolve, reject) =>
        canvas.toBlob(
          (blob) => (blob ? resolve(blob) : reject(new Error('This photo could not be read.'))),
          'image/jpeg',
          quality,
        ),
      )
    })
  } finally {
    image.close()
  }
}
