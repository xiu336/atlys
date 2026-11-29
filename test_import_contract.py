"""HTTP contracts for explicit recognition and non-model record validation."""
import base64
import io
import json
import unittest
from unittest.mock import patch
from PIL import Image
from app import create_app
from catalog import BASE
from copy import deepcopy


class ImportContractTests(unittest.TestCase):
    def setUp(self):
        self.client=create_app().test_client()
        buffer=io.BytesIO();Image.new('RGB',(120,200),'white').save(buffer,'PNG')
        self.image='data:image/png;base64,'+base64.b64encode(buffer.getvalue()).decode()
        self.model={'base_url':'http://127.0.0.1:9999','model':'vision-test','api_key':'private-test-key'}

    def product(self,**values):
        product={'id':'order_test','name':'确认后的商品','kind':'other','price':0,'price_known':False,'source_url':'','specs':[],'features':{},'import_source':'order_screenshot'}
        product.update(values)
        state=deepcopy(BASE);state['custom_products']=[product];state['owned'].append({'id':'order_test','status':'unknown'})
        return state

    @patch('order_import._vision_chat')
    def test_records_validate_never_calls_model(self,chat):
        response=self.client.post('/api/records/validate',json={'state':self.product(),'api_key':'must-be-removed'})
        self.assertEqual(response.status_code,200)
        data=response.get_json()['state']
        self.assertEqual(data['owned'][-1]['status'],'unknown')
        self.assertEqual(data['custom_products'][0]['price_known'],False)
        self.assertEqual(data['custom_products'][0]['features'],{})
        self.assertNotIn('api_key',json.dumps(data))
        chat.assert_not_called()

    def test_empty_url_allowed_only_for_imported_records(self):
        self.assertEqual(self.client.post('/api/records/validate',json={'state':self.product(import_source='')}).status_code,400)
        self.assertEqual(self.client.post('/api/records/validate',json={'state':self.product(source_url='javascript:alert(1)')}).status_code,400)

    @patch('order_import._vision_chat')
    def test_valid_extract_allowlists_fields(self,chat):
        chat.return_value={'items':[{'name':'键盘','kind':'keyboard','status':'uncertain','price':None,'specs':['黑色'],'thumbnail_bbox':[.1,.2,.3,.4],'customer_name':'私人姓名','order_id':'123456789123456789','features':{'usb_c_video':True}}],'warnings':['private-test-key 私人姓名']}
        response=self.client.post('/api/orders/extract',json={'image_data_url':self.image,'model':self.model})
        self.assertEqual(response.status_code,200)
        result=response.get_json();item=result['items'][0]
        self.assertEqual(item['status'],'unknown');self.assertIsNone(item['price'])
        self.assertEqual(set(item),{'name','kind','status','price','source_url','specs','thumbnail_bbox'})
        self.assertNotIn('私人姓名',json.dumps(result,ensure_ascii=False));self.assertNotIn(self.model['api_key'],json.dumps(result))
        self.assertEqual(result['model_info']['calls'],1)
        self.assertIn('no-store',response.headers['Cache-Control'])
        chat.assert_called_once()

    @patch('order_import._vision_chat')
    def test_invalid_image_is_rejected_before_model(self,chat):
        bad='data:image/png;base64,'+base64.b64encode(b'not an image').decode()
        for image in (bad,self.image.replace('image/png','image/jpeg'),'https://example.com/private-order.png'):
            self.assertEqual(self.client.post('/api/orders/extract',json={'image_data_url':image,'model':self.model}).status_code,400)
        chat.assert_not_called()

    @patch('order_import._vision_chat')
    def test_missing_vision_config_never_uses_env_model(self,chat):
        with patch.dict('os.environ',{'BUYRIGHT_LLM_BASE_URL':'https://example.com','BUYRIGHT_LLM_MODEL':'shopping-model','BUYRIGHT_LLM_API_KEY':'env-secret'}):
            for config in (None,{},dict(self.model,api_key='')):
                self.assertEqual(self.client.post('/api/orders/extract',json={'image_data_url':self.image,'model':config}).status_code,400)
        chat.assert_not_called()

    def test_route_specific_body_limits(self):
        # Larger screenshot JSON reaches image validation; ordinary record JSON stays bounded.
        payload=json.dumps({'image_data_url':'x'*700000,'model':self.model})
        self.assertEqual(self.client.post('/api/orders/extract',data=payload,content_type='application/json').status_code,400)
        self.assertEqual(self.client.post('/api/records/validate',data=payload,content_type='application/json').status_code,413)
        self.assertEqual(self.client.post('/api/orders/extract',data='x'*(3*1024*1024+1),content_type='application/json').status_code,413)

    @patch('order_import._vision_chat')
    def test_cross_origin_is_rejected_before_extraction(self,chat):
        response=self.client.post('/api/orders/extract',headers={'Origin':'https://unrelated.example'},json={'image_data_url':self.image,'model':self.model})
        self.assertEqual(response.status_code,403);chat.assert_not_called()


if __name__=='__main__':
    unittest.main()
