export const SCENARIO_CATEGORIES = [
  {
    key: 'creative', icon: 'sparkle', title: 'Creative and messaging', kicker: 'What to say, and how to say it',
    items: [
      { q: 'Which of these five ad hooks wins attention in the first three seconds?', deliver: 'Rank hooks by thumb-stop power, with the reason each one lands or fails.' },
      { q: 'Which benefits are true selling points, and which are just noise?', deliver: 'Separate real claims from weak claims, backed by respondent language.' },
      { q: 'Which landing-page headline feels more credible and clickable?', deliver: 'A/B credibility read, plus sharper rewrite directions.' },
    ],
  },
  {
    key: 'pricing', icon: 'coin', title: 'Pricing and value', kicker: 'What feels worth it',
    items: [
      { q: 'At $39, $49, and $59, where does value turn into resistance?', deliver: 'A pricing sweet spot and the point where buyers start to walk away.' },
      { q: 'If we raise price by 20%, what message keeps people from churning?', deliver: 'Tolerable price-increase framing, with risk segments called out.' },
      { q: 'What exactly makes this audience resist subscriptions?', deliver: 'A subscription-versus-one-time-purchase friction map.' },
    ],
  },
  {
    key: 'audience', icon: 'users', title: 'Audience and positioning', kicker: 'Who it is really for',
    items: [
      { q: 'Who actually cares about this product, and how do they cluster?', deliver: 'Audience segments, each with its core buying trigger.' },
      { q: 'Is anti-aging or barrier repair the stronger positioning angle?', deliver: 'Positioning acceptance comparison with evidence-backed rationale.' },
      { q: 'Why are they not buying? What are the top five objections?', deliver: 'A purchase-barrier map, grounded in respondent quotes.' },
    ],
  },
  {
    key: 'concept', icon: 'bolt', title: 'Concept and product validation', kicker: 'What is worth building',
    items: [
      { q: 'Would anyone pay for this new product concept, and who?', deliver: 'Concept-fit segments and the reasons they would buy.' },
      { q: 'Is this a real pain point or an invented need?', deliver: 'Demand-quality judgment with supporting evidence.' },
      { q: 'Which five features are must-haves, and which are gimmicks?', deliver: 'A feature priority stack for product and launch planning.' },
    ],
  },
  {
    key: 'competition', icon: 'compass', title: 'Competition and switching', kicker: 'How to win the switch',
    items: [
      { q: 'What would make people switch from a competitor to us?', deliver: 'Switch triggers ranked by intensity and credibility.' },
      { q: 'Why do former users quit after trying the product?', deliver: 'Churn and abandonment reasons, split by audience type.' },
      { q: 'What are people complaining about that nobody solves well?', deliver: 'White-space opportunities hiding inside crowded categories.' },
    ],
  },
  {
    key: 'growth', icon: 'chart', title: 'Channels and growth', kicker: 'Where trust is built',
    items: [
      { q: 'Where does this audience discover products, and whose opinion matters?', deliver: 'Channel preferences and trust sources for launch planning.' },
      { q: 'Which creator archetype is most persuasive for this audience?', deliver: 'Creator and KOL fit, based on how the audience evaluates trust.' },
      { q: 'What is the sentiment baseline, and which words should we avoid?', deliver: 'A sentiment baseline with language risks and taboo phrases.' },
    ],
  },
  {
    key: 'agency', icon: 'doc', title: 'Agency and consultant workflows', kicker: 'Proof for pitches and delivery',
    items: [
      { q: 'The night before a pitch, can we prove we understand the client’s customer?', deliver: 'A one-page audience insight deck for fast pre-sales work.' },
      { q: 'Which assumptions in the client brief are already weak?', deliver: 'Rapid assumption checks before the team commits to a direction.' },
      { q: 'Can each creative route come with evidence for why buyers would care?', deliver: 'Audience-backed rationale for creative recommendations.' },
    ],
  },
]

export const INDUSTRIES = [
  { name: 'Beauty and personal care', tier1: true, persona: '35-45 ingredient skeptic' },
  { name: 'Health and wellness', tier1: true, persona: 'Gym-goer who reads labels' },
  { name: 'Food and beverage', tier1: true, persona: 'Gen Z sugar-conscious buyer' },
  { name: 'Pets', tier1: true, persona: 'Pet parent who checks formulas' },
  { name: 'Fitness and sport', persona: 'At-home routine starter' },
  { name: 'Baby and parenting', persona: 'Safety-first new parent' },
  { name: 'Home appliances', persona: 'Renter looking for value' },
  { name: 'Consumer electronics', persona: 'Commuter who compares specs' },
  { name: 'Fashion', persona: 'Gen Z style explorer' },
  { name: 'Travel and outdoors', persona: 'Beginner camping buyer' },
  { name: 'SaaS and AI', persona: 'Indie creator with subscription fatigue' },
  { name: 'Personal finance', persona: 'Millennial FIRE community follower' },
  { name: 'Education and upskilling', persona: 'Adult learner who wants proof' },
  { name: 'Automotive', persona: 'EV buyer with range anxiety' },
]

export const GALLERY_IMAGES = [
  { src: '/imgs/solutions/01.webp', fallback: '/imgs/solutions/01.jpg', label: 'Skincare' },
  { src: '/imgs/solutions/02.webp', fallback: '/imgs/solutions/02.jpg', label: 'Makeup' },
  { src: '/imgs/solutions/03.webp', fallback: '/imgs/solutions/03.jpg', label: 'Supplements' },
  { src: '/imgs/solutions/04.webp', fallback: '/imgs/solutions/04.jpg', label: 'Coffee' },
  { src: '/imgs/solutions/05.webp', fallback: '/imgs/solutions/05.jpg', label: 'Food' },
  { src: '/imgs/solutions/06.webp', fallback: '/imgs/solutions/06.jpg', label: 'Pet care' },
  { src: '/imgs/solutions/07.webp', fallback: '/imgs/solutions/07.jpg', label: 'Pets' },
  { src: '/imgs/solutions/08.webp', fallback: '/imgs/solutions/08.jpg', label: 'Fitness' },
  { src: '/imgs/solutions/09.webp', fallback: '/imgs/solutions/09.jpg', label: 'Parenting' },
  { src: '/imgs/solutions/10.webp', fallback: '/imgs/solutions/10.jpg', label: 'Home' },
  { src: '/imgs/solutions/11.webp', fallback: '/imgs/solutions/11.jpg', label: 'Devices' },
  { src: '/imgs/solutions/12.webp', fallback: '/imgs/solutions/12.jpg', label: 'Fashion' },
  { src: '/imgs/solutions/13.webp', fallback: '/imgs/solutions/13.jpg', label: 'Travel' },
  { src: '/imgs/solutions/14.webp', fallback: '/imgs/solutions/14.jpg', label: 'Software' },
  { src: '/imgs/solutions/15.webp', fallback: '/imgs/solutions/15.jpg', label: 'Finance' },
  { src: '/imgs/solutions/16.webp', fallback: '/imgs/solutions/16.jpg', label: 'Mobility' },
]
