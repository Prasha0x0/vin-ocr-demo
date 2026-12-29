const domain = 'vin-ocr.prashansa.com.np';
const repo = 'https://github.com/Prasha0x0/vin-ocr-demo';
const config = {
  name: 'Plate Reader', slug: 'vin-ocr', domain, worker: 'vin-ocr-prashansa-com-np',
  description: 'Follow a stamped identifier from the metal through optical character recognition to its check digit.',
  author: 'Prashansa Tuladhar', repo, licence:'MIT',
  links: {portfolio:'https://prashansa.com.np',hub:'https://wia.prashansa.com.np',repo},
  palette:{
    light:{paper:'#f7f4eb',ink:'#222929',muted:'#545b58',line:'#8c928a'},
    dark:{paper:'#171e20',ink:'#f4f1e8',muted:'#c0c7c3',line:'#677471'}
  },
  accent:{light:'#205c3c',dark:'#b0e5b8'}, classes:['#b0e5b8','#ffd49b'],
  fonts:{display:'Newsreader, Georgia, serif',body:'Manrope, system-ui, sans-serif'},
  pages:{story:true,lab:true,paper:true,about:true},
  film:{focus:'center',duration:28,chapters:[
    ['plate',0,'Plate','Light across steel','A grazing light catches the stamped edges.','The plate carries an invented vehicle identifier. Four rivets hold it in place.'],
    ['finding',5,'Finding','Find the lines','The detector outlines three lines on the plate.','These quadrilaterals come from one saved run of the published reader.'],
    ['reading',8.7,'Reading','Lift the impression','The recogniser read the first stamp as the letter O.','The stamped pieces rise into a row. The VIN rules convert the initial O to the digit zero.'],
    ['rules',13,'Rules','Read the parts','Maker, descriptor, check digit, year, plant and serial.','The ninth position ties the stamped row to a calculation.'],
    ['proof',16.5,'Proof','Seat the check digit','256 divided by 11 leaves 3.','The ninth character matches. The engine returned ok because it found 17 characters after a VIN label and a valid check digit.'],
    ['return',23.5,'Return','Back to the bench','The pieces settle into their original impressions.','The light leaves the face of the plate.']
  ].map(([id,start,label,title,detail,reading])=>({id:String(id),start:Number(start),label:String(label),title:String(title),detail:String(detail),reading:String(reading)})),
  openingStills:[{id:"rake",start:1.5},{id:"wide-plate",start:3.4}],
  stills:{plate:.75,rake:2.45,"wide-plate":4.15,finding:6.2,reading:11.4,rules:14.8,proof:20,return:26.15},
  poster:{wide:2.45,tall:2.45,og:4.6,card:4.75},loop:{start:1.65,length:7}}
};
export const routes=['/','/lab/','/paper/','/about/'];
export default config;
