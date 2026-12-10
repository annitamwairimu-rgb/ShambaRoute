const productPhotos = {
  tomatoes: "tomatoes.jpg",
  potatoes: "potatoes.jpg",
  cabbages: "vegetable-market.jpg",
  onions: "onions.jpg",
  kale: "cabbages.jpg",
  maize: "corn.jpg",
  "vegetable market box": "vegetable-market.jpg",
  "kitenge fabric": "kitenge.jpg",
  "woven basket (kiondo)": "kiondo.jpg",
  "wooden furniture": "wooden-furniture.jpg",
  "charcoal briquettes": "charcoal-briquettes.jpg",
  honey: "honey.jpg",
  "peanut butter": "peanut-butter.jpg",
};

export function fallbackProductImage(name) {
  const photo = productPhotos[name.toLowerCase()];
  return photo ? `/product-images/${photo}` : "";
}
