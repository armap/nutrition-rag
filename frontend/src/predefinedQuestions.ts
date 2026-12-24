export type LocalizedText = {
  ca: string
  es: string
  en: string
}

/**
 * Predefined questions covering every section of the owner's nutrition framework:
 * macro-nutrients and their grouping, micro-nutrients, toxins and anti-nutrients,
 * food preparation, salt and water, milk kefir fermentation, and the varied /
 * keto-carnivorous diets.
 */
export const PREDEFINED_QUESTIONS: readonly LocalizedText[] = [
  {
    ca: 'Quina és la millor dieta per evitar el sobrepès i perdre pes?',
    es: '¿Cuál es la mejor dieta para evitar el sobrepeso y perder peso?',
    en: 'What is the best diet to avoid overweight and lose weight?',
  },
  {
    ca: 'Com s’han de separar i agrupar els macro-nutrients per evitar la resistència a la insulina?',
    es: '¿Cómo separar y agrupar los macro-nutrientes para evitar la resistencia a la insulina?',
    en: 'How should macro-nutrients be separated and grouped to avoid insulin resistance?',
  },
  {
    ca: 'Quina quantitat de proteïna i de col·làgen he de menjar al dia segons el meu pes?',
    es: '¿Cuánta proteína y colágeno debo comer al día según mi peso?',
    en: 'How much protein and collagen should I eat daily based on my body weight?',
  },
  {
    ca: 'Quins greixos són saludables i quins cal evitar (saturats, omega-3 i omega-6)?',
    es: '¿Qué grasas son saludables y cuáles conviene evitar (saturadas, omega-3 y omega-6)?',
    en: 'Which fats are healthy and which should be avoided (saturated, omega-3 and omega-6)?',
  },
  {
    ca: 'Quins carbohidrats són millors i com afecten la glucosa i la insulina?',
    es: '¿Qué carbohidratos son mejores y cómo afectan a la glucosa y a la insulina?',
    en: 'Which carbohydrates are best and how do they affect glucose and insulin?',
  },
  {
    ca: 'Per què cal limitar la fibra vegetal i quina quantitat és adequada?',
    es: '¿Por qué hay que limitar la fibra vegetal y qué cantidad es adecuada?',
    en: 'Why should plant fiber be limited and what amount is appropriate?',
  },
  {
    ca: 'Quins aliments no s’haurien de barrejar en un mateix àpat per evitar el «pantà metabòlic»?',
    es: '¿Qué alimentos no conviene mezclar en una misma comida para evitar el «pantano metabólico»?',
    en: 'Which foods should not be mixed in the same meal to avoid the "metabolic swamp"?',
  },
  {
    ca: 'Com cal repartir els macro-nutrients entre esmorzar, dinar i sopar?',
    es: '¿Cómo repartir los macro-nutrientes entre desayuno, comida y cena?',
    en: 'How should macro-nutrients be distributed across breakfast, lunch and dinner?',
  },
  {
    ca: 'Quines vitamines (A, B, C, D, E, K) i minerals són essencials i on els trobo?',
    es: '¿Qué vitaminas (A, B, C, D, E, K) y minerales son esenciales y dónde los encuentro?',
    en: 'Which vitamins (A, B, C, D, E, K) and minerals are essential, and where can I find them?',
  },
  {
    ca: 'Com s’han de distribuir els micro-nutrients essencials dins de cada macro-nutrient?',
    es: '¿Cómo se distribuyen los micro-nutrientes esenciales dentro de cada macro-nutriente?',
    en: 'How are essential micro-nutrients distributed within each macro-nutrient?',
  },
  {
    ca: 'Quins aliments aporten antioxidants i ajuden a generar glutatió?',
    es: '¿Qué alimentos aportan antioxidantes y ayudan a generar glutatión?',
    en: 'Which foods provide antioxidants and help generate glutathione?',
  },
  {
    ca: 'Com puc reduir els additius artificials, els pesticides i les substàncies químiques de la dieta?',
    es: '¿Cómo reducir los aditivos artificiales, los plaguicidas y las sustancias químicas de la dieta?',
    en: 'How can I reduce artificial additives, pesticides and chemical substances in my diet?',
  },
  {
    ca: 'Quins anti-nutrients naturals contenen les plantes i com s’eliminen amb la cocció o la fermentació?',
    es: '¿Qué anti-nutrientes naturales contienen las plantas y cómo se reducen con la cocción o la fermentación?',
    en: 'Which natural anti-nutrients do plants contain, and how are they reduced by cooking or fermentation?',
  },
  {
    ca: 'Per què els complements nutricionals i l’excés de nutrients poden ser perjudicials?',
    es: '¿Por qué los suplementos nutricionales y el exceso de nutrientes pueden ser perjudiciales?',
    en: 'Why can nutritional supplements and excess nutrients be harmful?',
  },
  {
    ca: 'Com s’han de preparar i cuinar les plantes, la carn, els ous, el peix i els làctics fermentats?',
    es: '¿Cómo preparar y cocinar las plantas, la carne, los huevos, el pescado y los lácteos fermentados?',
    en: 'How should plants, meat, eggs, fish and fermented dairy be prepared and cooked?',
  },
  {
    ca: 'Quanta sal natural cal consumir segons la quantitat de plantes i carbohidrats de la dieta?',
    es: '¿Cuánta sal natural hay que consumir según la cantidad de plantas y carbohidratos de la dieta?',
    en: 'How much natural salt is needed depending on the amount of plants and carbohydrates in the diet?',
  },
  {
    ca: 'Quina aigua mineralitzada és millor i per què no cal beure aigua embotellada constantment?',
    es: '¿Qué agua mineralizada es mejor y por qué no hace falta beber agua embotellada constantemente?',
    en: 'Which mineral-rich water is best and why is constantly drinking bottled water not recommended?',
  },
  {
    ca: 'Com es fermenta el kefir de llet de forma òptima, ràpida i fàcil?',
    es: '¿Cómo fermentar el kéfir de leche de forma óptima, rápida y fácil?',
    en: 'How can milk kefir be fermented optimally, quickly and easily?',
  },
  {
    ca: 'Quina llet i quins grànuls de kefir són millors, i com funcionen la sinèresi i el mètode backslopping?',
    es: '¿Qué leche y qué gránulos de kéfir son mejores, y cómo funcionan la sinéresis y el método backslopping?',
    en: 'Which milk and kefir grains are best, and how do syneresis and the backslopping method work?',
  },
  {
    ca: 'Quin és el menjar variat i òptimament saludable per a esmorzar, dinar i sopar?',
    es: '¿Cuál es el menú variado y óptimamente saludable para desayuno, comida y cena?',
    en: 'What is the varied and optimally healthy menu for breakfast, lunch and dinner?',
  },
  {
    ca: 'Quan i com cal aplicar la dieta keto-carnívora per revertir problemes metabòlics o digestius?',
    es: '¿Cuándo y cómo aplicar la dieta keto-carnívora para revertir problemas metabólicos o digestivos?',
    en: 'When and how should the keto-carnivore diet be applied to reverse metabolic or digestive problems?',
  },
]
