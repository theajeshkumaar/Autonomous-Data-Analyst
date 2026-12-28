import numpy as np

def cosine_similarity(a, b):
    dot_product = np.dot(a, b)

    magnitude_a = np.linalg.norm(a)
    magnitude_b = np.linalg.norm(b)

    if magnitude_a == 0 or magnitude_b == 0:
        raise ValueError("Vectors cannot be zero.")

    return dot_product / (magnitude_a * magnitude_b)


king = [3, 4]
queen = [4, 3]
laptop = [-4, 3]

print("King and Queen:",
      round(cosine_similarity(king, queen), 2))

print("King and Laptop:",
      round(cosine_similarity(king, laptop), 2))

print("Queen and Laptop:",
      round(cosine_similarity(queen, laptop), 2))